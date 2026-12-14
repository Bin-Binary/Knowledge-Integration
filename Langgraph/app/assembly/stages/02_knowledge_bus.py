# app/assembly/stages/02_knowledge_bus.py
from __future__ import annotations

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from components.internal_knowledge import create_default_knowledge_engine
from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    SessionVaultPool,
    get_user_memory_store,
)
from components.reflection import BudgetReflectionAgent
from config.budget_key_config import load_task_type_catalog
from infra.event_bus import AsyncEventBus, EventBusCatalog


@ContainerAssemblyRegistry.register_stage("knowledge_and_bus", priority=20)
def assemble_knowledge_and_bus(ctx: AssemblyContext) -> None:
    # 1. 自动扫描并注册所有事件总线订阅者（含同构记忆体候选沉淀订阅插件）
    EventBusCatalog.discover(("components.internal_knowledge.memory", "components.planning", "components.reflection"))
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

    # 2.1 用户级记忆（D10）：复合身份键存储，仅在知识库与 L3 开关同时开启时装配
    l3_cfg = ctx.sys_cfg.execution_budget.l3
    user_store = (
        get_user_memory_store(
            root=l3_cfg.resolved_root(),
            salt=l3_cfg.salt,
            retention_days=l3_cfg.retention_days,
        )
        if kn_cfg.enabled and l3_cfg.enabled
        else None
    )

    runtime_memory = (
        IsomorphicMemoryRouter(
            MemoryOpContext(
                pool=SessionVaultPool(
                    runtime_root=kn_cfg.runtime_memory_root,
                    max_cached=ctx.sys_cfg.execution_budget.memory.pool_max_cached,
                    index_cache_max=ctx.sys_cfg.execution_budget.memory.index_cache_max,
                ),
                global_storage=getattr(knowledge_engine, "storage", None),
                global_engine=knowledge_engine,
                user_store=user_store,
            )
        )
        if kn_cfg.enabled and knowledge_engine is not None
        else None
    )

    # 2.5 反思 agent（D5）：仅在知识库可用时启用；产出只落 debug 候选区，晋升走三阶段审核
    budget = ctx.sys_cfg.execution_budget
    reflection_agent = (
        BudgetReflectionAgent(
            vault_root=kn_cfg.vault_root,
            catalog=load_task_type_catalog(budget.resolved_task_type_catalog_path()),
        )
        if kn_cfg.enabled and kn_cfg.vault_root
        else None
    )

    event_bus.update_dependencies(
        {"runtime_memory": runtime_memory, "budget_reflection_agent": reflection_agent}
    )
    ctx.services.update(
        {
            "event_bus": event_bus,
            "knowledge_engine": knowledge_engine,
            "knowledge_max_iterations": kn_cfg.max_iterations,
            "runtime_memory": runtime_memory,
            "user_store": user_store,
        }
    )

