# /graphs/middlewares/knowledge_rag.py
"""执行前切面：框架语义激活召回，把静态认知前缀注入 rag_context 供下游执行器消费。"""
from __future__ import annotations

import inspect
import logging
from typing import Any, Dict, Optional

from graphs.middlewares.base import GraphMiddlewareProtocol, NextNodeFn
from graphs.state import MasterAgentState, extract_domain_context_from_state
from infra import log_execution
from protocols.knowledge import FrameKnowledgeProtocol

logger = logging.getLogger(__name__)

MAX_PREFIX_CHARS = 6000


class KnowledgeRagMiddleware(GraphMiddlewareProtocol):
    """[执行前切面] 全局只读背景知识召回中间件：三槽位激活 + 会话工作记忆 + L3 画像三段合并"""

    def __init__(
        self,
        engine: FrameKnowledgeProtocol,
        max_iterations: int = 1,
        runtime_memory: Any = None,
        working_top_k: int = 6,
        include_draft: bool = False,
    ) -> None:
        self._engine = engine
        self._max_iterations = max(1, int(max_iterations))
        self._runtime_memory = runtime_memory
        self._working_top_k = max(1, int(working_top_k))
        self._include_draft = include_draft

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
            slot_topic or getattr(intent_res, "rewritten_query", None) or current_input or ""
        ).strip()

    @staticmethod
    def _render_user_profile(state: MasterAgentState) -> Optional[str]:
        """把 L3 用户级长期事实渲染为规划可消费的规程约束段"""
        profile = state.get("user_profile") or {}
        facts = profile.get("l3_facts") if isinstance(profile, dict) else None
        if not isinstance(facts, dict) or not facts:
            return None
        lines = [f"- {str(k)}: {v}" for k, v in facts.items() if v]
        if not lines:
            return None
        return "【用户级长期偏好（L3，跨会话生效，规划须优先遵循）】\n" + "\n".join(lines)

    async def _activate_knowledge(self, query: str) -> Optional[str]:
        """框架语义激活：命中则渲染静态认知前缀，未命中或异常均降级跳过"""
        if not query:
            return None
        try:
            result = self._engine.activate_prefix(query, include_draft=self._include_draft)
            result = await result if inspect.isawaitable(result) else result
        except Exception as exc:
            logger.warning("[KnowledgeRag] 框架激活失败（已降级跳过）: %s", exc)
            return None
        if not getattr(result, "is_activated", False):
            return None
        entry = ", ".join(item.frame_name for item in result.entry_frames[: self._max_iterations])
        prefix = (result.rendered_prefix or "")[:MAX_PREFIX_CHARS].strip()
        if not prefix:
            return None
        return f"【已激活框架: {entry}】\n{prefix}"

    async def _search_working_memory(self, state: MasterAgentState) -> Optional[str]:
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

    @log_execution("middleware.knowledge_rag", level=logging.DEBUG)
    async def __call__(self, state: MasterAgentState, next_fn: NextNodeFn) -> Dict[str, Any]:
        decision = state.get("route_decision")
        # 若显式跳过检索，或目标本身就是主动知识沉淀 Agent（避免重复读写），直接放行
        if decision is None or decision.should_skip_knowledge or decision.target_node == "knowledge_agent":
            return await next_fn(state)

        query = self._resolve_problem_text(state)
        parts = [
            await self._activate_knowledge(query),
            await self._search_working_memory(state),
            self._render_user_profile(state),
        ]
        rag_text = "\n\n---\n\n".join(part for part in parts if part)
        rag_updates: Dict[str, Any] = {"rag_context": rag_text}
        enriched_state: MasterAgentState = {**state, **rag_updates}  # type: ignore[typeddict-item]
        downstream_updates = await next_fn(enriched_state)
        return {**rag_updates, **downstream_updates}