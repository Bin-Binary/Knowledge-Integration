from typing import Any, List, Optional, Protocol, runtime_checkable
from schemas.context import RouteContext
from schemas.execution import AgentStep
from schemas.plan import ExecutionPlan


@runtime_checkable
class BudgetAwarePlannerProtocol(Protocol):
    """可选能力协议（D14 相位 1）：接受粗键预算，只收紧不放开"""

    def apply_budget(
        self,
        *,
        max_rounds: int,
        max_concurrency: Optional[int] = None,
        max_probe_obs_chars: Optional[int] = None,
        max_context_bytes: Optional[int] = None,
    ) -> None:
        ...

@runtime_checkable
class PlannerProtocol(Protocol):
    """3. 任务规划组件协议"""

    async def create_plan(
        self, context: RouteContext
    ) -> ExecutionPlan:
        ...

    async def replan(
        self,
        context: RouteContext,
        original_plan: ExecutionPlan,
        completed_steps: List[AgentStep],
        error_reason: str,
    ) -> ExecutionPlan:
        ...
