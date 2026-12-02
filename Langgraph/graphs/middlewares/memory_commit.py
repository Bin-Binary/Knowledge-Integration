# /graphs/middlewares/memory_commit.py
import logging
from typing import Any, Dict

from graphs.middlewares.base import GraphMiddlewareProtocol, NextNodeFn
from graphs.state import MasterAgentState
from infra import log_execution
from protocols.persistence import MemoryCommitterProtocol

logger = logging.getLogger(__name__)


class MemoryCommitMiddleware(GraphMiddlewareProtocol):
    """[出口切面] 记忆提交幂等中间件（仅在无未恢复异常且存在有效回复时持久化）"""

    def __init__(self, committer: MemoryCommitterProtocol) -> None:
        self._committer = committer

    @property
    def middleware_id(self) -> str:
        return "memory_commit"

    @log_execution("middleware.memory_commit", level=logging.DEBUG)
    async def __call__(
        self,
        state: MasterAgentState,
        next_fn: NextNodeFn,
    ) -> Dict[str, Any]:
        exec_updates = await next_fn(state)
        merged_state: MasterAgentState = {**state, **exec_updates}  # type: ignore[typeddict-item]

        has_unresolved_error = merged_state.get("failure_context") is not None
        is_aborted_without_response = (
            merged_state.get("is_terminal", False)
            and not merged_state.get("final_response")
        )
        if has_unresolved_error or is_aborted_without_response or not merged_state.get("final_response"):
            logger.debug(
                "[MemoryCommitMiddleware] Skipping memory commit (error or empty response)."
            )
            return exec_updates

        commit_updates = await self._committer.commit_turn(dict(merged_state))
        return {**exec_updates, **(commit_updates or {})}
