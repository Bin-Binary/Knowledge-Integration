from __future__ import annotations

import inspect
import logging
from typing import Any, Dict

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from components.agents import AgentPluginCatalog, AgentRegistry
from components.agents.generic_workers import register_generic_pool_workers
from infra.deepagent.pool import DeepAgentPool

logger = logging.getLogger(__name__)


@ContainerAssemblyRegistry.register_stage("agents_and_pool", priority=35)
def assemble_agents_and_pool(ctx: AssemblyContext) -> None:
    sys_cfg = ctx.sys_cfg
    kn_cfg = sys_cfg.internal_knowledge
    adapters = ctx.services["adapters"]
    worker_budget = sys_cfg.execution_budget.worker.spec_overrides()

    # 1. 初始化基础设施层通用子代理池（配置收口在 infra/deepagent/default_workers.json）
    deep_agent_pool = DeepAgentPool.from_config(
        adapters=adapters,
        tool_registry=ctx.services["tool_registry"],
        skill_catalog=ctx.services.get("skill_catalog"),
        exception_mapper=ctx.services.get("exception_mapper"),
        workspace_root=sys_cfg.agent_workspace.workspace_root,
        overrides=getattr(sys_cfg, "deep_workers_override", None),
        base_overrides=worker_budget,
        max_pool_concurrency=8,
    )

    agent_registry = AgentRegistry()

    # 2. 将池内通用能力子代理（含监督代理）封装注册到同级 AgentRegistry
    generic_ids = register_generic_pool_workers(deep_agent_pool, agent_registry)

    # 3. 扫描并实例化其余无状态业务/功能/聊天 Agent
    AgentPluginCatalog.discover("components.agents")
    shared_deps: Dict[str, Any] = {
        "knowledge_engine": ctx.services.get("knowledge_engine"),
        "max_iterations": kn_cfg.max_iterations,
        "skill_catalog": ctx.services.get("skill_catalog"),
        "tool_registry": ctx.services["tool_registry"],
        "exception_mapper": ctx.services.get("exception_mapper"),
        "workspace_root": sys_cfg.agent_workspace.workspace_root,
        "deep_agent_pool": deep_agent_pool,
        "worker_overrides": worker_budget,
        "worker_budget_cfg": sys_cfg.execution_budget.worker,
    }

    for agent_id, spec in AgentPluginCatalog.all_specs().items():
        if agent_id == "plan_solve_agent" or agent_id in generic_ids:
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

    logger.info(
        "[Assembly:AgentsPool] 已装配 %d 个同级无状态执行器（含 %d 个通用池代理）。",
        len(agent_registry.list_active_ids()),
        len(generic_ids),
    )

    ctx.services.update(
        {
            "agent_registry": agent_registry,
            "deep_agent_pool": deep_agent_pool,
        }
    )
