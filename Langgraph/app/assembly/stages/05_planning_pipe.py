# app/assembly/stages/05_planning_pipe.py
from __future__ import annotations

import asyncio
import concurrent.futures
from typing import Dict, List, Optional

from langchain_core.tools import BaseTool

from app.assembly.param_binding import bind_kwargs
from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from config.budget_key_config import load_complexity_policy, load_task_type_catalog
from components.agents import AgentPluginCatalog, AgentRegistry
from components.planning import (
    DagTaskDispatcher,
    PlanAndSolveAgent,
    PlannerStrategyRegistry,
)
from infra.budget import build_budget_resolver
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import TargetDomain


def _collect_planner_tools_sync(tool_registry: Optional[ToolRegistryProtocol]) -> List[BaseTool]:
    """在同步装配阶段安全提取统筹者专属的轻量只读/思考工具"""
    if tool_registry is None:
        return []

    async def _fetch() -> List[BaseTool]:
        raw = await tool_registry.get_tools_for_agent("plan_governor")
        return [t for t in raw if t.name.startswith(("think__", "skill__"))]

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_fetch())

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _fetch()).result()


def _collect_planner_skills(skill_catalog: Optional[SkillCatalogProtocol]) -> Dict[str, str]:
    """提取统筹者可见的外部技能名录（name -> description），供规划阶段感知并前置展开 SOP"""
    if skill_catalog is None:
        return {}
    metas = skill_catalog.list_skills_for_agent("plan_governor")
    return {m.name: m.description for m in metas}


@ContainerAssemblyRegistry.register_stage("planning_pipeline", priority=40)
def assemble_planning_pipeline(ctx: AssemblyContext) -> None:
    AgentPluginCatalog.discover("components.planning")
    PlannerStrategyRegistry.discover("components.planning.strategies")

    agent_registry: AgentRegistry = ctx.services["agent_registry"]
    event_bus = ctx.services.get("event_bus")
    runtime_memory = ctx.services.get("runtime_memory")
    tool_registry = ctx.services.get("tool_registry")
    skill_catalog = ctx.services.get("skill_catalog")
    adapters = ctx.services["adapters"]

    # 1. 提取可用原子执行器能力快照（供 Planner 一步到位选定执行器，零二次路由开销）
    all_specs = AgentPluginCatalog.all_specs()
    available_workers: Dict[str, str] = {
        aid: (all_specs[aid].description if aid in all_specs else aid)
        for aid in agent_registry.list_active_ids()
        if aid != "plan_solve_agent" and (aid not in all_specs or all_specs[aid].plannable)
    }

    # 2. 提取统筹者专属轻量工具与外部规程名录
    planner_tools = _collect_planner_tools_sync(tool_registry)
    available_skills = _collect_planner_skills(skill_catalog)

    # 3. 组装可拔插规划策略 ➔ 控制论调度中枢 ➔ 协议适配器外壳
    budget = ctx.sys_cfg.execution_budget
    task_type_catalog = load_task_type_catalog(budget.resolved_task_type_catalog_path())
    complexity_policy = load_complexity_policy(budget.resolved_complexity_policy_path())
    budget_resolver = build_budget_resolver(
        budget,
        catalog=task_type_catalog,
        complexity_policy=complexity_policy,
        vault_root=ctx.sys_cfg.internal_knowledge.vault_root,
    )

    planner = PlannerStrategyRegistry.create(
        "cybernetic_dag",
        llm_client=adapters["planner"],
        available_workers=available_workers,
        available_skills=available_skills,
        tools=planner_tools,
        **bind_kwargs(PlannerStrategyRegistry.create, budget.planner_params()),
    )

    dispatcher = DagTaskDispatcher(
        **bind_kwargs(
            DagTaskDispatcher,
            {
                "planner": planner,
                "resolver": agent_registry,
                "runtime_memory": runtime_memory,
                "event_bus": event_bus,
                "budget_resolver": budget_resolver,
                **budget.dispatcher_params(),
            },
        )
    )

    agent_registry.register_instance(PlanAndSolveAgent(dispatcher=dispatcher))

    # 4. 启动路由完整性校验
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
