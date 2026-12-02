# /graphs/middlewares/knowledge_rag.py
import logging
from typing import Any, Dict

from components.internal_knowledge import (
    InternalKnowledgeEngineProtocol,
    PipelineEnvelope,
    ResolveProblem,
)
from graphs.middlewares.base import GraphMiddlewareProtocol, NextNodeFn
from graphs.state import MasterAgentState, extract_domain_context_from_state
from infra import log_execution

logger = logging.getLogger(__name__)


class KnowledgeRagMiddleware(GraphMiddlewareProtocol):
    """
    [执行前切面] 全局只读背景知识召回中间件（原 knowledge:fast_retrieve）：
    - 当路由决定不跳过知识库，且目标并非主动学习节点（knowledge_agent）时，
      自动执行快速检索并注入 rag_context 供下游执行器消费。
    """

    def __init__(
        self,
        engine: InternalKnowledgeEngineProtocol,
        max_iterations: int = 1,
    ) -> None:
        self._engine = engine
        self._max_iterations = max_iterations

    @property
    def middleware_id(self) -> str:
        return "knowledge_rag"

    @staticmethod
    def _build_read_envelope(
        state: MasterAgentState, max_iterations: int
    ) -> PipelineEnvelope:
        trace_id = state.get("trace_id") or "unknown_trace"
        session_id = state.get("session_id") or "default_agent"
        current_input, _ = extract_domain_context_from_state(state)

        intent_res = state.get("intent_result")
        decision = state.get("route_decision")
        slot_topic = (
            (intent_res.primary_query if intent_res else None)
            or (decision.params.get("topic") if decision else None)
            or (decision.params.get("raw_arg") if decision else None)
        )
        problem_text = (
            slot_topic
            or getattr(intent_res, "rewritten_query", None)
            or current_input
        ).strip()

        return PipelineEnvelope(
            trace_id=trace_id,
            max_iterations=max_iterations,
            problem_resolution=ResolveProblem(
                problem_id=f"read_{trace_id}",
                problem=problem_text or "未指定明确检索问题",
                agent_id=session_id,
            ),
        )

    @staticmethod
    def _extract_rag_text(envelope: PipelineEnvelope) -> str | None:
        resolution = envelope.problem_resolution
        if not resolution:
            return None
        if getattr(resolution, "resultant_situation", None):
            return resolution.resultant_situation
        items = getattr(resolution, "resolutions", None) or []
        snippets = [getattr(i, "content", None) or str(i) for i in items if i]
        return "\n\n---\n\n".join(snippets) if snippets else None

    @log_execution("middleware.knowledge_rag", level=logging.DEBUG)
    async def __call__(
        self,
        state: MasterAgentState,
        next_fn: NextNodeFn,
    ) -> Dict[str, Any]:
        decision = state.get("route_decision")
        # 若显式跳过检索，或目标本身就是主动知识沉淀 Agent（避免重复读写），直接放行
        if (
            decision is None
            or decision.should_skip_knowledge
            or decision.target_node == "knowledge_agent"
        ):
            return await next_fn(state)

        envelope = self._build_read_envelope(state, self._max_iterations)
        updated_env = await self._engine.fast_retrieve(envelope)
        rag_text = self._extract_rag_text(updated_env)

        rag_updates: Dict[str, Any] = {"rag_context": rag_text}
        enriched_state: MasterAgentState = {**state, **rag_updates}  # type: ignore[typeddict-item]
        downstream_updates = await next_fn(enriched_state)
        return {**rag_updates, **downstream_updates}
