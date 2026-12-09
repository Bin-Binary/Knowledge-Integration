# app/assembly/stages/04_planning_pipe.py
from __future__ import annotations

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from components.agents import AgentPluginCatalog, AgentRegistry
from components.planning import (
    PlanAndSolveAgent,
    PlannerStrategyRegistry,
    TaskDispatcher,
)
from schemas import TargetDomain

@ContainerAssemblyRegistry.register_stage("planning_pipeline", priority=40)
def assemble_planning_pipeline(ctx: AssemblyContext) -> None:
    AgentPluginCatalog.discover("components.planning")
    PlannerStrategyRegistry.discover("components.planning")

    agent_registry: AgentRegistry = ctx.services["agent_registry"]
    event_bus = ctx.services["event_bus"]
    runtime_memory = ctx.services.get("runtime_memory")
    skill_catalog = ctx.services.get("skill_catalog")
    tool_registry = ctx.services["tool_registry"]
    adapters = ctx.services["adapters"]

    dispatcher = TaskDispatcher(
        resolver=agent_registry,
        event_bus=event_bus,
        llm_client=adapters.get("router") or adapters["planner"],
        runtime_memory=runtime_memory,
        max_concurrency=4,
    )
    event_bus.update_dependencies({"dispatcher": dispatcher})

    orchestrator = PlannerStrategyRegistry.create(
        "event_driven",
        llm_client=adapters["planner"],
        event_bus=event_bus,
        tool_registry=tool_registry,
        runtime_memory=runtime_memory,
        skill_catalog=skill_catalog,
        workspace_root=ctx.sys_cfg.agent_workspace.workspace_root,
        max_explore_rounds=3,
        max_replans=3,
    )

    agent_registry.register_instance(PlanAndSolveAgent(event_orchestrator=orchestrator))

    # 启动路由完整性校验
    active_ids = set(agent_registry.list_active_ids())
    route_cfg = ctx.biz_cfg.route_catalog
    if route_cfg.default_fallback_node not in active_ids:
        raise ValueError(f"启动校验失败：default_fallback_node='{route_cfg.default_fallback_node}' 未注册。")
    for intent_name, spec in route_cfg.routes.items():
        if spec.target_domain == TargetDomain.EXECUTION and spec.target_node not in active_ids:
            raise ValueError(f"启动校验失败：意图 '{intent_name}' 指向的 '{spec.target_node}' 未注册。")

    ctx.services["base_graph_deps"] = {
        "intent_recognizer": ctx.services["intent_recognizer"],
        "router": ctx.services["router"],
        "agent_resolver": agent_registry,
        "recovery_manager": ctx.services["recovery_manager"],
        "map_exception": ctx.services["exception_mapper"],
    }
