# /graphs/middlewares/route_approval.py
import logging
from typing import Any, Dict

from langgraph.types import interrupt

from graphs.middlewares.base import GraphMiddlewareProtocol, NextNodeFn
from graphs.state import MasterAgentState
from infra import log_execution
from protocols import HumanApprovalGateProtocol

logger = logging.getLogger(__name__)


class RouteApprovalMiddleware(GraphMiddlewareProtocol):
    """[执行前切面] 路由级高危节点审批门禁中间件（原 governance_graph）"""

    def __init__(self, gate: HumanApprovalGateProtocol) -> None:
        self._gate = gate

    @property
    def middleware_id(self) -> str:
        return "route_approval"

    @log_execution("middleware.route_approval", level=logging.DEBUG)
    async def __call__(
        self,
        state: MasterAgentState,
        next_fn: NextNodeFn,
    ) -> Dict[str, Any]:
        decision = state.get("route_decision")
        if decision is None:
            return await next_fn(state)

        if not self._gate.requires_approval(decision, dict(state)):
            return await next_fn(state)

        logger.info(
            "[RouteApprovalMiddleware] Suspending for human approval on target='%s'",
            decision.target_node,
        )

        # 裸露触发原生 interrupt，由 compose_middlewares 显式放行 GraphInterrupt
        approval_payload = interrupt(
            {
                "event": "HUMAN_APPROVAL_REQUIRED",
                "target_node": decision.target_node,
                "params": decision.params,
                "reason": decision.reason,
            }
        )

        merged_state = {**dict(state), "human_approval_payload": approval_payload}
        is_approved = await self._gate.verify_approval(merged_state)

        if not is_approved:
            logger.warning(
                "[RouteApprovalMiddleware] Approval rejected for target='%s'",
                decision.target_node,
            )
            return {
                "is_terminal": True,
                "final_response": "该高危操作未获得人工审批通过，任务已安全终止。",
            }

        logger.info(
            "[RouteApprovalMiddleware] Approval granted for target='%s'",
            decision.target_node,
        )
        return await next_fn(state)
