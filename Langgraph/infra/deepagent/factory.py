# infra/deepagent/factory.py
from __future__ import annotations

import logging
from typing import Any, List, Optional, Sequence

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from infra.backends.factory import BackendFactory
from infra.deepagent.spec import DEEPAGENTS_RESERVED_TOOL_NAMES, DeepWorkerSpec
from infra.deepagent.subagents import (
    build_worker_middlewares,
    load_agents_contract,
    prepare_subagents,
)
from infra.observability import log_execution
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from infra.skills.skill_loader import DeepAgentSkillLoader
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol

logger = logging.getLogger(__name__)


class DeepAgentRuntimeFactory:
    """单体 DeepAgent 运行时构建工厂"""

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
        _ = backup_model  # 统一容灾已下沉至 ResilientChatModel，保留参数向后兼容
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

        effective_ws = spec.workspace_root if spec.backend_profile != "ephemeral" else None
        skill_loader = DeepAgentSkillLoader(skill_catalog=skill_catalog)
        resolved_skills = skill_loader.get_skill_dirs_for_agent(
            spec.worker_name,
            extra_dirs=spec.skills_dirs,
            workspace_root=effective_ws,
        )

        agents_contract = load_agents_contract(effective_ws)
        effective_system_prompt = (
            f"{spec.system_prompt}\n\n{agents_contract}" if agents_contract else spec.system_prompt
        )

        middlewares = build_worker_middlewares(
            scoped_name=spec.worker_name,
            spec=spec,
            effective_ws=effective_ws,
            sanitizer=sanitizer,
            exception_mapper=exception_mapper,
            max_rounds=spec.max_rounds,
        )
        prepared_subagents = prepare_subagents(
            spec,
            safe_tools=safe_tools,
            effective_ws=effective_ws,
            agents_contract=agents_contract,
            sanitizer=sanitizer,
            exception_mapper=exception_mapper,
        )

        worker_graph = create_deep_agent(
            model=primary_model,
            tools=safe_tools,
            system_prompt=effective_system_prompt,
            middleware=middlewares,
            subagents=prepared_subagents,
            skills=resolved_skills if resolved_skills else None,
            interrupt_on=dict(spec.local_interrupt_on) if spec.local_interrupt_on else None,
            checkpointer=checkpointer if spec.local_interrupt_on else None,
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
