from __future__ import annotations

from typing import AsyncIterator, List, Optional

from components.agents.registry import AgentPluginCatalog, AgentRegistry
from infra.deepagent.pool import DeepAgentPool, PooledWorkerEntry
from schemas import AgentResponse, AgentStep, AgentToken, RouteContext, RouteDecision


class GenericPoolWorkerAdapter:
    """将 infra.deepagent.pool 中的通用能力子代理封装为同级无状态 AgentProtocol 实例"""

    def __init__(self, pool: DeepAgentPool, entry: PooledWorkerEntry) -> None:
        self._pool = pool
        self._entry = entry

    @property
    def agent_id(self) -> str:
        return self._entry.spec.worker_name

    @staticmethod
    def _build_blocks(decision: Optional[RouteDecision]) -> List[str]:
        if decision is None:
            return []
        reason = getattr(decision, "reasoning", None)
        if isinstance(reason, str) and reason.strip():
            return [f"【调度路由指引】\n{reason.strip()}"]
        return []

    def apply_budget(self, *, max_rounds: Optional[int] = None) -> None:
        """D14 相位 2 预算能力协议：把层级键解析结果透传给池内 Runner 的运行期轮次预算"""
        self._entry.runner.apply_budget(max_rounds=max_rounds)

    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        return await self._pool.execute(
            self.agent_id,
            context,
            extra_system_blocks=self._build_blocks(decision),
        )

    async def stream(
        self,
        context: RouteContext,
        decision: RouteDecision,
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        response = await self.run(context, decision)
        for step in response.steps:
            yield step
        yield response

def register_generic_pool_workers(
    pool: DeepAgentPool,
    agent_registry: AgentRegistry,
) -> List[str]:
    """将池内所有通用基础子代理同步注册为同级无状态 Agent（供上游路由与 Planner 调度）"""
    registered: List[str] = []
    for entry in pool.all_entries():
        adapter = GenericPoolWorkerAdapter(pool, entry)
        AgentPluginCatalog.register_plugin(
            agent_id=adapter.agent_id,
            description=entry.description,
            plannable=entry.plannable,
            default_llm_role=entry.default_llm_role,
        )(GenericPoolWorkerAdapter)
        agent_registry.register_instance(adapter)
        registered.append(adapter.agent_id)
    return registered
