# /graphs/guards.py
import inspect
import logging
from typing import Any, Callable, Optional

from graphs.state import MasterAgentState

logger = logging.getLogger(__name__)

DEFAULT_MAX_RECOVERY_ATTEMPTS = 3


def wrap_recovery_node(
    raw_node: Callable[[MasterAgentState], Any],
    max_attempts: int = DEFAULT_MAX_RECOVERY_ATTEMPTS,
) -> Callable[[MasterAgentState], Any]:
    """
    自愈循环熔断器（兼容同步/异步节点）：
    1. 累加 _recovery_attempts，超过 max_attempts 强制返回 {"is_terminal": True} 终止死循环；
    2. 在调用底层 recovery_node 前提取 failure_context.failed_stage 写入 _last_failed_node；
    3. 当 recovery_outcome.is_recovered=True 时强制清空 failure_context=None。
    """

    def _post_process(
        state: MasterAgentState,
        raw_result: Any,
        attempts: int,
        last_failed_node: Optional[str],
    ) -> dict[str, Any]:
        update = dict(raw_result or {})
        merged_state = {**state, **update}
        outcome = merged_state.get("recovery_outcome")

        if last_failed_node is not None:
            update["_last_failed_node"] = last_failed_node

        if outcome is not None and getattr(outcome, "is_recovered", False):
            update["failure_context"] = None

        update["_recovery_attempts"] = attempts
        return update

    async def _guarded_recovery(state: MasterAgentState) -> dict[str, Any]:
        attempts = int(state.get("_recovery_attempts", 0)) + 1
        if attempts > max_attempts:
            logger.error(
                "[Guards] Max recovery attempts (%d) exceeded; forcing terminal termination.",
                max_attempts,
            )
            return {"_recovery_attempts": attempts, "is_terminal": True}

        orig_failure = state.get("failure_context")
        last_failed_stage = (
            getattr(orig_failure, "failed_stage", None)
            or getattr(orig_failure, "failed_node", None)
            if orig_failure
            else None
        )
        res = raw_node(state)
        raw_result = await res if inspect.isawaitable(res) else res
        return _post_process(state, raw_result, attempts, last_failed_stage)

    return _guarded_recovery
