# infra/deepagent/factory.py
from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from infra.backends.factory import BackendFactory
from infra.deepagent.spec import (
    DEEPAGENTS_RESERVED_TOOL_NAMES,
    SUBAGENT_INHERITED_READONLY_TOOLS,
    DeepWorkerSpec,
)
from infra.middlewares.deepagent_telemetry import DeepAgentTelemetryMiddleware
from infra.middlewares.deepagent_bridge import DeepAgentGuardMiddleware
from infra.middlewares.deepagent_context_window import DeepAgentContextWindowMiddleware
from infra.middlewares.deepagent_tool_sanitizer import DeepAgentToolSanitizerMiddleware
from infra.observability import log_execution
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from infra.skills.skill_loader import DeepAgentSkillLoader
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol

logger = logging.getLogger(__name__)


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
            if tool.name in DEEPAGENTS_RESERVED_TOOL_NAMES:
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
            t for t in safe_tools if t.name in SUBAGENT_INHERITED_READONLY_TOOLS
        ]

        subagent_list: List[Dict[str, Any]] = list(raw_subagents) if raw_subagents else []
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

        effective_ws = spec.workspace_root if spec.backend_profile != "ephemeral" else None
        agents_contract = cls._load_agents_contract(effective_ws)
        effective_system_prompt = (
            f"{spec.system_prompt}\n\n{agents_contract}" if agents_contract else spec.system_prompt
        )

        middlewares: List[Any] = [
            DeepAgentGuardMiddleware(
                worker_name=spec.worker_name,
                sanitizer=sanitizer,
                exception_mapper=exception_mapper,
            ),
            DeepAgentTelemetryMiddleware(
                worker_name=spec.worker_name,
                emit_telemetry=spec.enable_telemetry,
            ),
        ]
        if spec.enable_in_task_compaction:
            middlewares.append(
                DeepAgentContextWindowMiddleware(
                    worker_name=spec.worker_name,
                    keep_recent=spec.in_task_keep_recent,
                )
            )
        if effective_ws:
            middlewares.append(
                DeepAgentToolSanitizerMiddleware(workspace_root=effective_ws)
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
            middleware=middlewares,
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
