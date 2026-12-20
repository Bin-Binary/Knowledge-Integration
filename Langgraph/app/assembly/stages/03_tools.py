# app/assembly/stages/03_tools.py
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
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
        logger.error("[Assembly:Tools] 集成清单加载失败: %s", exc)
        return None


@ContainerAssemblyRegistry.register_stage("tools_and_integrations", priority=30)
def assemble_tools_and_integrations(ctx: AssemblyContext) -> None:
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
        knowledge_engine=ctx.services.get("knowledge_engine"),
        mcp_manager=mcp_manager,
        runtime_memory=ctx.services.get("runtime_memory"),
    )

    ctx.services.update(
        {
            "skill_catalog": skill_catalog,
            "mcp_manager": mcp_manager,
            "tool_registry": tool_registry,
        }
    )
