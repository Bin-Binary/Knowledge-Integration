# components/planning/plan_solve_agent.py
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from components.agents.registry import AgentPluginCatalog
from components.planning.orchestrator import EventDrivenPlanOrchestrator
from components.planning.todo_board import TodoEventStreamBridge
from infra import log_execution
from protocols import AgentProtocol
from schemas import AgentResponse, AgentStep, AgentToken, RouteContext, RouteDecision


@AgentPluginCatalog.register_plugin(
    agent_id="plan_solve_agent",
    description="复杂任务事件驱动规划与三层调度编排器（内部统筹者，不作为原子节点参与规划）",
    plannable=False,
    default_llm_role="executor",
)
class PlanAndSolveAgent(AgentProtocol):
    """统一收口编排插件（委托给 EventDrivenPlanOrchestrator 执行三层解耦规划与实时 Todo 看板追踪）"""

    def __init__(self, event_orchestrator: EventDrivenPlanOrchestrator) -> None:
        self._orchestrator = event_orchestrator

    @property
    def agent_id(self) -> str:
        return "plan_solve_agent"

    @log_execution("PlanAndSolveAgent.run")
    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        return await self._orchestrator.execute(context, decision)

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        step_counter = 1
        yield AgentStep(
            step_index=step_counter,
            thought="启动事件驱动三层规划与实时 Todo 看板...",
            action="event_plan",
        )

        board_queue = TodoEventStreamBridge.subscribe(context.session_id)

        async def _run_and_close() -> AgentResponse:
            try:
                return await self._orchestrator.execute(context, decision)
            finally:
                TodoEventStreamBridge.close_session(context.session_id)

        exec_task = asyncio.create_task(_run_and_close())
        try:
            while True:
                snapshot = await board_queue.get()
                if snapshot is None:
                    break
                step_counter += 1
                yield AgentStep(
                    step_index=step_counter,
                    thought="实时更新执行看板进度",
                    action="todo_progress",
                    observation=snapshot,
                )

            resp = await exec_task
            if resp.final_answer:
                yield AgentToken(content=resp.final_answer)
            yield resp
        finally:
            if not exec_task.done():
                exec_task.cancel()
            TodoEventStreamBridge.unsubscribe(context.session_id, board_queue)
