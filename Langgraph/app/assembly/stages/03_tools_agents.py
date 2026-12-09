# app/assembly/stages/03_tools_agents.py
from __future__ import annotations

import inspect
import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from components.agents import AgentPluginCatalog, AgentRegistry
from infra.mcp.client_manager import McpClientManager
from infra.skills.catalog_loader import SkillCatalog
from infra.tools import AggregatedToolRegistry
from schemas.integration import IntegrationManifest

logger = logging.getLogger(__name__)

def _load_manifest(config_path: str) -> Optional[IntegrationManifest]:
    path = Path(config_path)
    if not path.is_file():
        return None
    try:
        return IntegrationManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except Exception as exc:
        logger.error("[Assembly:ToolsAgents] 集成清单加载失败: %s", exc)
        return None

@ContainerAssemblyRegistry.register_stage("tools_and_agents", priority=30)
def assemble_tools_and_agents(ctx: AssemblyContext) -> None:
    sys_cfg = ctx.sys_cfg
    skill_catalog: Optional[SkillCatalog] = None
    mcp_manager: Optional[McpClientManager] = None

    if sys_cfg.integration.enabled:
        manifest = _load_manifest(sys_cfg.integration.config_path)
        if manifest is not None:
            manifest_dir = Path(sys_cfg.integration.config_path).resolve().parent
            skill_catalog = SkillCatalog(manifest=manifest, manifest_dir=manifest_dir)
            if manifest.mcpServers:
                mcp_manager = McpClientManager(manifest=manifest)

    kn_cfg = sys_cfg.internal_knowledge
    tool_registry = AggregatedToolRegistry.build_from_catalog(
        allowed_roots=sys_cfg.agent_workspace.resolved_allowed_roots(),
        require_approval_for_writes=False,
        skill_catalog=skill_catalog,
        node_executable=sys_cfg.integration.node_executable,
        knowledge_vault_root=kn_cfg.vault_root if kn_cfg.enabled else None,
        mcp_manager=mcp_manager,
        runtime_memory=ctx.services.get("runtime_memory"),
    )

    # 扫描原子执行器包（通用对话、知识学习、纯单步原子工具代理）
    AgentPluginCatalog.discover("components.agents")
    agent_registry = AgentRegistry()
    adapters = ctx.services["adapters"]
    shared_deps: Dict[str, Any] = {
        "knowledge_engine": ctx.services.get("knowledge_engine"),
        "max_iterations": kn_cfg.max_iterations,
        "skill_catalog": skill_catalog,
        "tool_registry": tool_registry,
        "exception_mapper": ctx.services.get("exception_mapper"),
        "workspace_root": sys_cfg.agent_workspace.workspace_root,
    }

    for agent_id, spec in AgentPluginCatalog.all_specs().items():
        if agent_id == "plan_solve_agent":
            continue
        if agent_id == "knowledge_agent" and shared_deps["knowledge_engine"] is None:
            continue

        llm = adapters.get(spec.default_llm_role, adapters["executor"])
        sig = inspect.signature(spec.agent_cls.__init__)
        init_kwargs: Dict[str, Any] = {"llm_client": llm}
        for param_name in sig.parameters:
            if param_name not in ("self", "llm_client") and param_name in shared_deps:
                init_kwargs[param_name] = shared_deps[param_name]
        agent_registry.register_instance(spec.agent_cls(**init_kwargs))

    ctx.services.update(
        {
            "skill_catalog": skill_catalog,
            "mcp_manager": mcp_manager,
            "tool_registry": tool_registry,
            "agent_registry": agent_registry,
        }
    )
