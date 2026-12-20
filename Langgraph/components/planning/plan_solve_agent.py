from __future__ import annotations

from typing import AsyncIterator

from components.agents.registry import AgentPluginCatalog
from components.planning.dispatcher import DagTaskDispatcher
from protocols import AgentProtocol
from schemas import AgentResponse, AgentStep, AgentToken, RouteContext, RouteDecision

_STREAM_CHUNK_CHARS = 512
_MIN_CHUNK_RATIO = 0.5
_BOUNDARY_CHARS = ("\n\n", "\n", "。", "！", "？", "；", ".", "!", "?", ";", "，", ",")


def _chunk_boundary(text: str, limit: int) -> int:
    """在 limit 内就近寻找段落/句子边界，找不到则硬切"""
    window = text[:limit]
    floor = int(limit * _MIN_CHUNK_RATIO)
    for sep in _BOUNDARY_CHARS:
        idx = window.rfind(sep)
        if idx >= floor:
            return idx + len(sep)
    return limit


def _split_text(text: str, limit: int = _STREAM_CHUNK_CHARS) -> list[str]:
    """长答复按边界分块，保持语义连贯的同时让前端渐进渲染"""
    chunks: list[str] = []
    rest = text
    while len(rest) > limit:
        cut = _chunk_boundary(rest, limit)
        chunks.append(rest[:cut])
        rest = rest[cut:]
    if rest:
        chunks.append(rest)
    return chunks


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
        for chunk in _split_text(resp.final_answer or ""):
            yield AgentToken(content=chunk)
        yield resp