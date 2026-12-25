# /infra/deepagent/runner.py
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from infra.backends.factory import BackendFactory
from infra.backends.permissions import WorkspacePathGuard
from infra.backends.verification import verify_claims
from infra.exceptions import ProcessCulminationRelaySignal
from infra.deepagent.factory import DeepAgentRuntimeFactory
from infra.deepagent.spec import DeepWorkerSpec, extract_chat_models
from infra.deepagent.middlewares import (
    DeepAgentExecutionError,
    map_deepagent_exception,
)
from infra.observability import log_execution
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import AgentResponse, AgentStatus, AgentStep, RouteContext
from infra.deepagent.middlewares.context_window import (
    CONTEXT_BYTES_BUDGET_VAR,
    CONTEXT_STATS_VAR,
    LAST_EVENT_VAR,
    ROUND_BOX_VAR,
    ROUND_BUDGET_VAR,
)

logger = logging.getLogger(__name__)


class DeepAgentWorkerRunner:
    """
    面向平台 AgentPlugin 的开箱即用 DeepAgent 单体执行器包装：
    - 支持同步 __init__ 实例化（完美契合 app/container.py 同步装配流程）；
    - 首次调用时异步懒加载授权工具并编译 DeepAgent 图实例后缓存复用（带并发编译锁）；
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
        self._budget_max_rounds: Optional[int] = None
        self._budget_max_context_bytes: Optional[int] = None
        self._compile_lock = asyncio.Lock()
        # 与工具链同源的路径守卫：ephemeral 无宿主机路径语义，返回 None 表示跳过核验
        self._guard: Optional[WorkspacePathGuard] = BackendFactory.create_guard(
            spec.backend_profile,
            workspace_root=spec.workspace_root,
            allowed_roots=spec.allowed_roots or None,
            extra_rules=spec.extra_path_rules,
        )

    def apply_budget(
        self,
        *,
        max_rounds: Optional[int] = None,
        max_context_bytes: Optional[int] = None,
    ) -> None:
        """D14 相位 2 预算能力协议：按计划解析结果覆盖本次执行的轮次与上下文体积上限。

        只覆盖运行期熔断阈值，不改动 DeepWorkerSpec 静态档位；未传值时保持静态档位不变。
        """
        if max_rounds is not None:
            self._budget_max_rounds = max(1, int(max_rounds))
        if max_context_bytes is not None:
            self._budget_max_context_bytes = max(4096, int(max_context_bytes))

    def _effective_recursion_limit(self) -> int:
        """把动态轮次预算折算为递归硬上限，保证软熔断（max_rounds）先于硬递归触发"""
        base = int(self._spec.recursion_limit)
        if self._budget_max_rounds is None:
            return base
        scaled = int(self._budget_max_rounds) * int(self._spec.recursion_per_round)
        limit = max(base, scaled)
        if limit != base:
            logger.info(
                "[BudgetApply] worker=%s max_rounds=%d recursion_limit=%d(静态 %d, 每轮 %d superstep)",
                self._spec.worker_name, self._budget_max_rounds, limit, base,
                self._spec.recursion_per_round,
            )
        return limit

    def _augment_relay_imprint(self, relay: ProcessCulminationRelaySignal) -> None:
        """D1 轨道 B：接力熔断轮 tools 已被剥离，由代码侧逐条核验 LLM 落盘声明。

        只把 guard 校验通过且真实存在的路径写入 verified_files；
        LLM 自然语言交接文本保持原样，语义上仅作线索（unverified），不得作为完成依据。
        """
        imprint = relay.imprint_legacy if isinstance(relay.imprint_legacy, dict) else {}
        claims = imprint.get("verified_files") or []
        if not isinstance(claims, (list, tuple)):
            claims = [claims]

        if self._guard is None:
            imprint["verified_files"] = []
            imprint["missing_files"] = [str(c) for c in claims]
            imprint["rejected_by_guard"] = []
            logger.warning(
                "[RelayVerify:%s] 后端无宿主机路径语义（ephemeral），声明不可核验，已全部降级为缺失。",
                self._spec.worker_name,
            )
            relay.imprint_legacy = imprint
            return

        result = verify_claims(self._guard, [str(c) for c in claims])
        imprint["verified_files"] = result.verified
        imprint["missing_files"] = result.missing
        imprint["rejected_by_guard"] = result.rejected_by_guard
        relay.imprint_legacy = imprint
        logger.info(
            "[RelayVerify:%s] 声明 %d 条 → 可信 %d / 缺失 %d / 被拒 %d",
            self._spec.worker_name, len(claims), len(result.verified), len(result.missing),
            len(result.rejected_by_guard),
        )

    async def ensure_compiled(self) -> CompiledStateGraph[Any, Any, Any, Any]:
        """协程安全的懒加载与图编译缓存（双重检查锁防并发重复构建）"""
        if self._compiled_graph is not None:
            return self._compiled_graph

        async with self._compile_lock:
            if self._compiled_graph is None:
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
        run_config: Dict[str, Any] = {"recursion_limit": self._effective_recursion_limit()}
        if thread_id:
            run_config["configurable"] = {"thread_id": thread_id}

        round_token = ROUND_BOX_VAR.set([0])
        context_token = CONTEXT_STATS_VAR.set([0, 0])
        event_token = LAST_EVENT_VAR.set(None)
        budget_token = (
            ROUND_BUDGET_VAR.set(self._budget_max_rounds)
            if self._budget_max_rounds is not None
            else None
        )
        ctx_bytes_token = (
            CONTEXT_BYTES_BUDGET_VAR.set(self._budget_max_context_bytes)
            if self._budget_max_context_bytes is not None
            else None
        )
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
                    "context_bytes_peak": (CONTEXT_STATS_VAR.get() or [0, 0])[0],
                    "context_fold_total": (CONTEXT_STATS_VAR.get() or [0, 0])[1],
                },
            )
        except ProcessCulminationRelaySignal as relay:
            self._augment_relay_imprint(relay)
            raise
        except Exception as exc:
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
        finally:
            if ctx_bytes_token is not None:
                CONTEXT_BYTES_BUDGET_VAR.reset(ctx_bytes_token)
            if budget_token is not None:
                ROUND_BUDGET_VAR.reset(budget_token)
            LAST_EVENT_VAR.reset(event_token)
            CONTEXT_STATS_VAR.reset(context_token)
            ROUND_BOX_VAR.reset(round_token)

