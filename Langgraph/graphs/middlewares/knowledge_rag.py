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
        runtime_memory: Any = None,
        working_top_k: int = 6,
    ) -> None:
        self._engine = engine
        self._max_iterations = max_iterations
        self._runtime_memory = runtime_memory
        self._working_top_k = max(1, int(working_top_k))

    @property
    def middleware_id(self) -> str:
        return "knowledge_rag"

    @staticmethod
    def _resolve_problem_text(state: MasterAgentState) -> str:
        """解析本轮检索主题：优先意图槽位，其次改写查询，最后回退原始输入"""
        current_input, _ = extract_domain_context_from_state(state)
        intent_res = state.get("intent_result")
        decision = state.get("route_decision")
        slot_topic = (
            (intent_res.primary_query if intent_res else None)
            or (decision.params.get("topic") if decision else None)
            or (decision.params.get("raw_arg") if decision else None)
        )
        return str(
            slot_topic
            or getattr(intent_res, "rewritten_query", None)
            or current_input
            or ""
        ).strip()

    @staticmethod
    def _render_user_profile(state: MasterAgentState) -> str | None:
        """把 L3 用户级长期事实渲染为规划可消费的规程约束段"""
        profile = state.get("user_profile") or {}
        facts = profile.get("l3_facts") if isinstance(profile, dict) else None
        if not isinstance(facts, dict) or not facts:
            return None
        lines = [f"- {str(k)}: {v}" for k, v in facts.items() if v]
        if not lines:
            return None
        return "【用户级长期偏好（L3，跨会话生效，规划须优先遵循）】\n" + "\n".join(lines)

    async def _search_working_memory(self, state: MasterAgentState) -> str | None:
        """召回当前会话已沉淀的工作记忆，使会话内知识可反哺规划与执行"""
        if self._runtime_memory is None:
            return None
        session_id = str(state.get("session_id") or "").strip()
        if not session_id:
            return None
        query = self._resolve_problem_text(state)
        if not query:
            return None
        try:
            text = await self._runtime_memory.search(
                session_id=session_id, query=query, scope="working", top_k=self._working_top_k
            )
        except Exception as exc:
            logger.warning("[KnowledgeRag] 会话级工作记忆召回失败（已降级跳过）: %s", exc)
            return None
        if not text or "未检索到" in text:
            return None
        return f"【会话级工作记忆（本会话已沉淀）】\n{text}"

    @staticmethod
    def _build_read_envelope(
        state: MasterAgentState, max_iterations: int
    ) -> PipelineEnvelope:
        trace_id = state.get("trace_id") or "unknown_trace"
        session_id = state.get("session_id") or "default_agent"
        problem_text = KnowledgeRagMiddleware._resolve_problem_text(state)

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
        working_text = await self._search_working_memory(state)
        profile_text = self._render_user_profile(state)
        rag_text = "\n\n---\n\n".join(
            part for part in (rag_text, working_text, profile_text) if part
        )

        rag_updates: Dict[str, Any] = {"rag_context": rag_text}
        enriched_state: MasterAgentState = {**state, **rag_updates}  # type: ignore[typeddict-item]
        downstream_updates = await next_fn(enriched_state)
        return {**rag_updates, **downstream_updates}
