# infra/cybernetics/hooks/baseline.py
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, Optional

from infra.cybernetics.activity import DEFAULT_RISK_THRESHOLDS
from infra.cybernetics.hooks.registry import (
    CyberneticCallContext,
    CyberneticHook,
    CyberneticHookRegistry,
)
from infra.cybernetics.protocol import (
    ControlRiskProfile,
    ImprintReflectionCounterBite,
    ReducedEvent,
    TargetProcess,
)

logger = logging.getLogger(__name__)


@CyberneticHookRegistry.register("baseline_reinjection")
class BaselineReinjectionHook(CyberneticHook):
    """校验返回或注入的 TargetProcess / ReducedEvent 时效梯度，过期自动熔断返回 None"""

    def __init__(
        self,
        thresholds: Optional[Dict[ControlRiskProfile, float]] = None,
        on_counter_bite: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._thresholds = thresholds or DEFAULT_RISK_THRESHOLDS
        self._on_counter_bite = on_counter_bite

    def after_call(self, ctx: CyberneticCallContext, result: Any) -> Any:
        _ = ctx
        if result is None:
            return None

        if isinstance(result, ReducedEvent):
            latch_ts = result.terminal_node_culmination
            state = result.resultant_state
            profile = (
                state.control_risk_profile
                if isinstance(state, TargetProcess)
                else ControlRiskProfile.PARAMETRIC_DYNAMIC
            )
        elif isinstance(result, TargetProcess):
            latch_ts = result.chronological_gradient_latch_time
            profile = result.control_risk_profile
        else:
            raise TypeError(f"Baseline asset must fulfill TargetProcess or ReducedEvent, got {type(result)}")

        phase_lag = max(0.0, time.time() - latch_ts)
        max_allowed = self._thresholds.get(profile, 60.0)

        if phase_lag > max_allowed:
            msg = (
                f"[Cybernetics:BaselineReinjection] 触发防印记反噬 ({ImprintReflectionCounterBite.__name__}) | "
                f"profile={profile.name} | lag={phase_lag:.2f}s > {max_allowed:.1f}s，丢弃过期基线。"
            )
            logger.warning(msg)
            if self._on_counter_bite is not None:
                self._on_counter_bite(msg)
            return None
        return result
