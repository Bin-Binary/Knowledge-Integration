# infra/deepagent_runtime.py
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple
import platform
from pathlib import Path

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, ConfigDict, Field

from infra.backends.factory import BackendFactory, BackendProfile
from infra.backends.permissions import PathAccessRule
from infra.middlewares.deepagent_bridge import (
    DeepAgentExecutionError,
    DeepAgentGuardMiddleware,
    map_deepagent_exception,
)
from infra.observability import log_execution
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from infra.skills.skill_loader import DeepAgentSkillLoader
from infra.tools.registry import AggregatedToolRegistry
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import AgentResponse, AgentStatus, AgentStep, RouteContext

logger = logging.getLogger(__name__)

# DeepAgents 原生注入的保留工具名集合（防止自定义 ToolProvider 重复注册引发冲突）
_DEEPAGENTS_RESERVED_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "ls",
        "read_file",
        "write_file",
        "edit_file",
        "glob",
        "grep",
        "execute",
        "task",
        "write_todos",
    }
)


def extract_chat_models(llm_client: Any) -> Tuple[BaseChatModel, Optional[BaseChatModel]]:
    """
    从平台适配器/中间件洋葱链（ModelFailoverMiddleware -> LocalJsonHealerMiddleware -> HybridLangChainAdapter）
    中无损提取底层主、备 BaseChatModel 实例，供 create_deep_agent 使用。
    """
    if isinstance(llm_client, BaseChatModel):
        return llm_client, None

    curr = llm_client
    backup_wrapper = None

    # 剥离外层中间件
    for _ in range(5):
        if hasattr(curr, "_primary"):
            backup_wrapper = getattr(curr, "_backup", None)
            curr = getattr(curr, "_primary")
        elif hasattr(curr, "_inner"):
            curr = getattr(curr, "_inner")
        else:
            break

    primary_model = getattr(curr, "chat_model", curr)
    if not isinstance(primary_model, BaseChatModel):
        raise TypeError(
            f"无法从 '{type(llm_client).__name__}' 中提取有效的 BaseChatModel 实例。"
        )

    backup_model: Optional[BaseChatModel] = None
    if backup_wrapper is not None:
        b_curr = backup_wrapper
        for _ in range(5):
            if hasattr(b_curr, "_inner"):
                b_curr = getattr(b_curr, "_inner")
            else:
                break
        candidate = getattr(b_curr, "chat_model", b_curr)
        if isinstance(candidate, BaseChatModel):
            backup_model = candidate

    return primary_model, backup_model


class DeepWorkerSpec(BaseModel):
    """单体 DeepAgent 工作节点不可变配置规范（Strict DIP：不反向依赖上层模块）"""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    worker_name: str
    system_prompt: str
    backend_profile: BackendProfile = "ephemeral"
    workspace_root: Optional[str] = None
    allowed_roots: Tuple[str, ...] = ()
    extra_path_rules: Tuple[PathAccessRule, ...] = ()
    enable_shell: bool = False
    shell_timeout_sec: float = 60.0
    skills_dirs: Tuple[str, ...] = ()
    internal_subagents: Tuple[Dict[str, Any], ...] = ()
    local_interrupt_on: Dict[str, Any] = Field(default_factory=dict)
    enable_telemetry: bool = True
    recursion_limit: int = 80

class DeepAgentWorkerRunner:
    """
    面向平台 AgentPlugin 的开箱即用 DeepAgent 单体执行器包装：
    - 支持同步 __init__ 实例化（完美契合 app/container.py 同步装配流程）；
    - 首次调用时异步懒加载授权工具并编译 DeepAgent 图实例后缓存复用；
    - 自动将 RouteContext 转换为输入消息，并将执行结果及工具调用轨迹转换为标准 AgentResponse。
    """

    def __init__(
        self,
        spec: DeepWorkerSpec,
        *,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        sanitizer: Optional[InputSanitizationPipeline] = None,
        checkpointer: Optional[BaseCheckpointSaver[Any]] = None,
        extra_tools: Sequence[BaseTool] = (),
    ) -> None:
        self._spec = spec
        self._primary_model, self._backup_model = extract_chat_models(llm_client)
        self._tool_registry = tool_registry
        self._skill_catalog = skill_catalog
        self._exception_mapper = exception_mapper
        self._sanitizer = sanitizer
        self._checkpointer = checkpointer
        self._extra_tools = tuple(extra_tools)
        self._compiled_graph: Optional[CompiledStateGraph[Any, Any, Any, Any]] = None

    async def ensure_compiled(self) -> CompiledStateGraph[Any, Any, Any, Any]:
        """懒加载工具并编译 DeepAgent 图实例（首次调用后缓存）"""
        if self._compiled_graph is not None:
            return self._compiled_graph

        self._compiled_graph = await DeepAgentRuntimeFactory.build_worker(
            self._spec,
            primary_model=self._primary_model,
            backup_model=self._backup_model,
            tool_registry=self._tool_registry,
            skill_catalog=self._skill_catalog,
            exception_mapper=self._exception_mapper,
            sanitizer=self._sanitizer,
            checkpointer=self._checkpointer,
            extra_tools=self._extra_tools,
        )
        return self._compiled_graph

    @staticmethod
    def _build_input_messages(
        context: RouteContext,
        extra_system_blocks: Sequence[str] = (),
    ) -> List[Any]:
        messages: List[Any] = []
        for msg in context.safe_history[-6:]:
            if msg.role == "user":
                messages.append(HumanMessage(content=msg.content))
            elif msg.role == "assistant":
                messages.append(AIMessage(content=msg.content))

        user_parts: List[str] = []
        if extra_system_blocks:
            user_parts.extend(extra_system_blocks)
        if context.rag_context:
            user_parts.append(f"【内部知识库参考资料】\n{context.rag_context}")
        user_parts.append(context.current_input)

        messages.append(HumanMessage(content="\n\n".join(user_parts)))
        return messages

    @staticmethod
    def _extract_steps_and_answer(messages: Sequence[Any]) -> Tuple[str, List[AgentStep]]:
        """从 DeepAgent 最终状态消息列表中提取结构化 AgentStep 轨迹与最终文本答复"""
        steps: List[AgentStep] = []
        tool_outputs: Dict[str, str] = {}

        for msg in messages:
            if isinstance(msg, ToolMessage):
                tool_outputs[msg.tool_call_id] = str(msg.content)

        for msg in messages:
            if isinstance(msg, AIMessage):
                for tc in getattr(msg, "tool_calls", None) or []:
                    tc_name = str(tc.get("name", "unknown"))
                    tc_args = tc.get("args") or {}
                    tc_id = str(tc.get("id", ""))
                    obs = tool_outputs.get(tc_id, "")
                    steps.append(
                        AgentStep(
                            step_index=len(steps) + 1,
                            thought=f"调用工具 `{tc_name}`",
                            action=tc_name,
                            action_input=tc_args if isinstance(tc_args, dict) else {"raw": str(tc_args)},
                            observation=obs[:2000],
                        )
                    )

        final_text = ""
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.content:
                final_text = str(msg.content).strip()
                break

        return final_text, steps

    @log_execution("DeepAgentWorkerRunner.run")
    async def run(
        self,
        context: RouteContext,
        *,
        extra_system_blocks: Sequence[str] = (),
        thread_id: Optional[str] = None,
    ) -> AgentResponse:
        graph = await self.ensure_compiled()
        input_messages = self._build_input_messages(context, extra_system_blocks)
        run_config: Dict[str, Any] = {"recursion_limit": self._spec.recursion_limit}
        if thread_id:
            run_config["configurable"] = {"thread_id": thread_id}

        try:
            result_state = await graph.ainvoke(
                {"messages": input_messages},
                config=run_config,
            )
            all_messages = result_state.get("messages") or []
            final_text, steps = self._extract_steps_and_answer(all_messages)

            if not steps:
                steps.append(
                    AgentStep(
                        step_index=1,
                        thought="直接推理生成最终结果",
                        action="deepagent_direct_reply",
                    )
                )

            return AgentResponse(
                status=AgentStatus.COMPLETED,
                final_answer=final_text or "任务执行完成。",
                steps=steps,
                metadata={
                    "worker_name": self._spec.worker_name,
                    "backend_profile": self._spec.backend_profile,
                    "executed_tool_calls": len(steps),
                },
            )
        except Exception as exc:
            # 严禁吞掉 LangGraph 原生审批中断控制流
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt"):
                raise
            if isinstance(exc, DeepAgentExecutionError):
                raise
            if self._exception_mapper is not None:
                raise map_deepagent_exception(
                    exc,
                    mapper=self._exception_mapper,
                    worker_name=self._spec.worker_name,
                    user_query=context.current_input,
                ) from exc
            logger.error("[DeepAgentWorkerRunner:%s] 执行失败: %s", self._spec.worker_name, exc)
            return AgentResponse(
                status=AgentStatus.FAILED,
                final_answer=f"执行失败: {exc}",
                error_message=str(exc),
            )


# 子智能体默认继承的自定义增强工具白名单（原生文件工具由 deepagents 框架自动挂载）
_SUBAGENT_INHERITED_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "git__log",
        "git__show_batch",
        "git__status_diff",
        "skill__read_doc",
    }
)


class DeepAgentRuntimeFactory:
    """单体 DeepAgent 运行时构建工厂"""

    @staticmethod
    def _load_agents_contract(workspace_root: Optional[str]) -> str:
        """编译期从工作区根目录加载 AGENTS.md 公共环境契约并渲染动态变量"""
        if not workspace_root or not str(workspace_root).strip():
            return ""
        resolved_ws = Path(workspace_root).resolve()
        agents_md_path = resolved_ws / "AGENTS.md"
        if not agents_md_path.is_file():
            logger.warning("[DeepAgentRuntime] 未找到环境契约文件: %s", agents_md_path)
            return ""
        raw = agents_md_path.read_text(encoding="utf-8")
        return (
            raw.replace("{{WORKSPACE_ROOT}}", str(resolved_ws))
            .replace("{{OS_NAME}}", platform.system())
        )
        
    @staticmethod
    def _filter_non_conflicting_tools(
        tools: Sequence[BaseTool],
        worker_name: str,
    ) -> List[BaseTool]:
        filtered: List[BaseTool] = []
        for tool in tools:
            if tool.name in _DEEPAGENTS_RESERVED_TOOL_NAMES:
                logger.warning(
                    "[DeepAgentRuntime:%s] 跳过与 DeepAgents 原生保留名称冲突的工具: '%s'",
                    worker_name,
                    tool.name,
                )
                continue
            filtered.append(tool)
        return filtered

    @classmethod
    def _prepare_subagents(
        cls,
        raw_subagents: Sequence[Dict[str, Any]],
        safe_tools: Sequence[BaseTool],
        worker_name: str,
        agents_contract: str = "",
    ) -> Optional[List[Dict[str, Any]]]:
        """为内部子智能体注入公共环境契约与批量增强工具，保留并发读写吞吐"""
        tool_by_name: Dict[str, BaseTool] = {t.name: t for t in safe_tools}
        inherited_readonly_tools: List[BaseTool] = [
            t for t in safe_tools if t.name in _SUBAGENT_INHERITED_READONLY_TOOLS
        ]

        subagent_list: List[Dict[str, Any]] = list(raw_subagents) if raw_subagents else []
        # 显式声明 general-purpose，确保其继承 AGENTS.md 路径规范与只读增强工具（同时保留原生并发 write_file/edit_file 能力）
        if subagent_list and not any(str(sa.get("name")) == "general-purpose" for sa in subagent_list):
            subagent_list.append(
                {
                    "name": "general-purpose",
                    "description": (
                        "通用并发执行子智能体：擅长多文件并发读取、源码分析与按目标路径并发批量落盘知识文档。"
                    ),
                    "system_prompt": (
                        "你是一个高效、严谨的并发执行子智能体。\n"
                        "1. 读取多个源码文件时，必须在同一轮响应中并发调用多个 `read_file`；\n"
                        "2. 生成多个输出文件时，必须在同一轮响应中并发调用多个 `write_file` 直接落盘到指定虚拟路径（必须以 `/` 开头）；\n"
                        "3. 完成后仅返回已落盘文件路径列表及简短执行摘要。"
                    ),
                }
            )

        if not subagent_list:
            return None

        contract_suffix = f"\n\n{agents_contract}" if agents_contract else ""
        prepared: List[Dict[str, Any]] = []

        for sa in subagent_list:
            sa_copy = dict(sa)
            sa_name = str(sa_copy.get("name", "unnamed_subagent"))
            explicit_tools = sa_copy.get("tools")

            if contract_suffix and sa_copy.get("system_prompt"):
                sa_copy["system_prompt"] = str(sa_copy["system_prompt"]) + contract_suffix

            if explicit_tools is None:
                if inherited_readonly_tools:
                    sa_copy["tools"] = list(inherited_readonly_tools)
                    logger.info(
                        "[DeepAgentRuntime:%s] 子智能体 '%s' 自动继承 %d 个批量增强工具: %s",
                        worker_name,
                        sa_name,
                        len(inherited_readonly_tools),
                        [t.name for t in inherited_readonly_tools],
                    )
            elif isinstance(explicit_tools, Sequence) and not isinstance(explicit_tools, (str, bytes)):
                resolved_tools: List[BaseTool] = []
                for item in explicit_tools:
                    if isinstance(item, BaseTool):
                        resolved_tools.append(item)
                    elif isinstance(item, str) and item in tool_by_name:
                        resolved_tools.append(tool_by_name[item])
                sa_copy["tools"] = resolved_tools

            prepared.append(sa_copy)

        return prepared

    @classmethod
    @log_execution("DeepAgentRuntime.build_worker")
    async def build_worker(
        cls,
        spec: DeepWorkerSpec,
        *,
        primary_model: BaseChatModel,
        backup_model: Optional[BaseChatModel] = None,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        sanitizer: Optional[InputSanitizationPipeline] = None,
        checkpointer: Optional[BaseCheckpointSaver[Any]] = None,
        extra_tools: Sequence[BaseTool] = (),
    ) -> CompiledStateGraph[Any, Any, Any, Any]:
        backend = BackendFactory.create(
            profile=spec.backend_profile,
            workspace_root=spec.workspace_root,
            allowed_roots=spec.allowed_roots or None,
            extra_rules=spec.extra_path_rules,
            enable_shell=spec.enable_shell,
            shell_timeout_sec=spec.shell_timeout_sec,
        )

        raw_tools: List[BaseTool] = []
        if tool_registry is not None:
            raw_tools.extend(await tool_registry.get_tools_for_agent(spec.worker_name))
        if extra_tools:
            raw_tools.extend(extra_tools)
        safe_tools = cls._filter_non_conflicting_tools(raw_tools, spec.worker_name)

        skill_loader = DeepAgentSkillLoader(skill_catalog=skill_catalog)
        resolved_skills = skill_loader.get_skill_dirs_for_agent(
            spec.worker_name,
            extra_dirs=spec.skills_dirs,
            workspace_root=spec.workspace_root if spec.backend_profile != "ephemeral" else None,
        )

        # 仅在非内存沙箱模式下加载并全局注入 AGENTS.md
        effective_ws = spec.workspace_root if spec.backend_profile != "ephemeral" else None
        agents_contract = cls._load_agents_contract(effective_ws)
        effective_system_prompt = (
            f"{spec.system_prompt}\n\n{agents_contract}" if agents_contract else spec.system_prompt
        )

        guard_middleware = DeepAgentGuardMiddleware(
            worker_name=spec.worker_name,
            backup_model=backup_model,
            sanitizer=sanitizer,
            exception_mapper=exception_mapper,
            emit_telemetry=spec.enable_telemetry,
            workspace_root=effective_ws,
        )

        effective_checkpointer = checkpointer if spec.local_interrupt_on else None
        prepared_subagents = cls._prepare_subagents(
            spec.internal_subagents,
            safe_tools,
            spec.worker_name,
            agents_contract=agents_contract,
        )

        worker_graph = create_deep_agent(
            model=primary_model,
            tools=safe_tools,
            system_prompt=effective_system_prompt,
            middleware=[guard_middleware],
            subagents=prepared_subagents,
            skills=resolved_skills if resolved_skills else None,
            interrupt_on=dict(spec.local_interrupt_on) if spec.local_interrupt_on else None,
            checkpointer=effective_checkpointer,
            backend=backend,
            name=spec.worker_name,
        )

        logger.info(
            "[DeepAgentRuntime] Built worker '%s' | backend=%s | shell=%s | tools=%d | skills=%d | subagents=%d | agents_md=%s",
            spec.worker_name,
            spec.backend_profile,
            spec.enable_shell,
            len(safe_tools),
            len(resolved_skills),
            len(prepared_subagents or ()),
            bool(agents_contract),
        )
        return worker_graph
