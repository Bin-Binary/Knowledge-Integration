# /graphs/middlewares/context_guard.py
import logging
from typing import Any, Dict

from graphs.middlewares.base import GraphMiddlewareProtocol, NextNodeFn
from graphs.state import MasterAgentState
from infra import log_execution
from protocols.persistence import ContextWindowGuardProtocol

logger = logging.getLogger(__name__)


class ContextGuardMiddleware(GraphMiddlewareProtocol):
    """[入口切面] 历史消息裁剪与上下文窗口治理中间件"""

    def __init__(self, guard: ContextWindowGuardProtocol) -> None:
        self._guard = guard

    @property
    def middleware_id(self) -> str:
        return "context_guard"

    @log_execution("middleware.context_guard", level=logging.DEBUG)
    async def __call__(
        self,
        state: MasterAgentState,
        next_fn: NextNodeFn,
    ) -> Dict[str, Any]:
        guard_updates = await self._guard.prepare_context(dict(state))
        merged_state: MasterAgentState = {**state, **guard_updates}  # type: ignore[typeddict-item]

        # 若上下文守卫直接判定本轮终止（如超限拦截），短路跳过下游核心节点
        if merged_state.get("is_terminal", False):
            return guard_updates

        downstream_updates = await next_fn(merged_state)
        return {**guard_updates, **downstream_updates}
