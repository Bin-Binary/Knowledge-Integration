from __future__ import annotations

from typing import AsyncIterator

from components.agents.registry import AgentPluginCatalog
from components.planning.dispatcher import DagTaskDispatcher
from protocols import AgentProtocol
from schemas import AgentResponse, AgentStep, AgentToken, RouteContext, RouteDecision


@AgentPluginCatalog.register_plugin(
    agent_id="plan_solve_agent",
    description="控制论宏观规划与高并发 DAG 编排执行入口",
    plannable=False,
    default_llm_role="planner",
)
class PlanAndSolveAgent(AgentProtocol):
    """纯协议适配器外壳：零状态零队列，全权委托 DagTaskDispatcher 执行"""

    def __init__(self, *, dispatcher: DagTaskDispatcher) -> None:
        self._dispatcher = dispatcher

    @property
    def agent_id(self) -> str:
        return "plan_solve_agent"

    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        return await self._dispatcher.execute(context, decision)

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        resp = await self.run(context, decision)
        for step in resp.steps:
            yield step
        if resp.final_answer:
            yield AgentToken(content=resp.final_answer)
        yield resp
