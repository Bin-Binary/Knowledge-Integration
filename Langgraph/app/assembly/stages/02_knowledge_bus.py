# app/assembly/stages/02_knowledge_bus.py
from __future__ import annotations

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from components.internal_knowledge import create_default_knowledge_engine
from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    SessionVaultPool,
)
from infra.event_bus import AsyncEventBus, EventBusCatalog


@ContainerAssemblyRegistry.register_stage("knowledge_and_bus", priority=20)
def assemble_knowledge_and_bus(ctx: AssemblyContext) -> None:
    # 1. 自动扫描并注册所有事件总线订阅者（含同构记忆体候选沉淀订阅插件）
    EventBusCatalog.discover(("components.internal_knowledge.memory", "components.planning"))
    event_bus = AsyncEventBus(max_payload_bytes=16384)

    # 2. 装配全局知识引擎与在线同构工作记忆路由
    kn_cfg = ctx.sys_cfg.internal_knowledge
    adapters = ctx.services["adapters"]

    knowledge_engine = (
        create_default_knowledge_engine(
            llm_client=adapters["knowledge"],
            vault_root=kn_cfg.vault_root,
            workspace_root=kn_cfg.workspace_root,
            quality_threshold=kn_cfg.quality_threshold,
            max_concurrency=kn_cfg.max_concurrency,
            organize_timeout_seconds=kn_cfg.organize_timeout_seconds,
        )
        if kn_cfg.enabled
        else None
    )

    runtime_memory = (
        IsomorphicMemoryRouter(
            MemoryOpContext(
                pool=SessionVaultPool(runtime_root=kn_cfg.runtime_memory_root),
                global_storage=getattr(knowledge_engine, "storage", None),
                global_engine=knowledge_engine,
            )
        )
        if kn_cfg.enabled and knowledge_engine is not None
        else None
    )

    event_bus.update_dependencies({"runtime_memory": runtime_memory})
    ctx.services.update(
        {
            "event_bus": event_bus,
            "knowledge_engine": knowledge_engine,
            "knowledge_max_iterations": kn_cfg.max_iterations,
            "runtime_memory": runtime_memory,
        }
    )

