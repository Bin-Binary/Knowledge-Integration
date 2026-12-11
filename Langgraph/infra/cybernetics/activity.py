# infra/cybernetics/activity.py
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, Optional, Sequence

from infra.cybernetics.protocol import (
    ControlRiskProfile,
    CulminationTrigger,
    GovernorActivity,
    ImprintReflectionCounterBite,
    OperationalMotive,
    ReducedEvent,
    TargetProcess,
)
from infra.cybernetics.snapshot import ExecutionCostSnapshot, ReducedEventSnapshot

logger = logging.getLogger(__name__)

DEFAULT_RISK_THRESHOLDS: Dict[ControlRiskProfile, float] = {
    ControlRiskProfile.IMMUNE_OR_STATIC: 86400.0,
    ControlRiskProfile.PARAMETRIC_DYNAMIC: 1800.0,
    ControlRiskProfile.HIGHLY_COMPRESSED: 60.0,
}


class BaseGovernorActivity(GovernorActivity):
    """[# Activity] 标准调控基类：赋予编排器或调度器原生的维度剪切与基线重注入主权"""

    def __init__(
        self,
        motive: OperationalMotive = OperationalMotive.REALIZE_AN_INTENTION,
        risk_thresholds: Optional[Dict[ControlRiskProfile, float]] = None,
        on_counter_bite: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._motive = motive
        self._risk_thresholds = risk_thresholds or DEFAULT_RISK_THRESHOLDS
        self._on_counter_bite = on_counter_bite

    @property
    def operational_motive(self) -> OperationalMotive:
        return self._motive

    def strip_dimension(
        self,
        process: TargetProcess,
        *,
        trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED,
        spatial_span: Optional[Sequence[str]] = None,
        start_time: Optional[float] = None,
        energy_dissipation: Optional[Dict[str, Any]] = None,
        imprint_legacy: Optional[Dict[str, Any]] = None,
    ) -> ReducedEventSnapshot[TargetProcess]:
        if not isinstance(process, TargetProcess):
            raise TypeError(f"受控对象必须满足 TargetProcess 契约，实际收到: {type(process)}")

        latch_time = time.time()
        origin_ts = start_time if start_time is not None else process.chronological_gradient_latch_time
        cost_fact = ExecutionCostSnapshot(
            spatial_span=list(spatial_span or [type(self).__name__]),
            temporal_span_seconds=max(0.0, latch_time - origin_ts),
            energy_dissipation=dict(energy_dissipation or {}),
        )
        return ReducedEventSnapshot(
            resultant_state=process,
            cost_fact=cost_fact,
            trigger=trigger,
            terminal_node_culmination=latch_time,
            imprint_legacy=dict(imprint_legacy or {}),
        )

    def reinject_baseline(self, event: ReducedEvent) -> Optional[Dict[str, Any]]:
        if not isinstance(event, ReducedEvent):
            raise TypeError(f"输入基线必须满足 ReducedEvent 契约，实际收到: {type(event)}")

        state = event.resultant_state
        profile = (
            state.control_risk_profile
            if isinstance(state, TargetProcess)
            else ControlRiskProfile.PARAMETRIC_DYNAMIC
        )
        phase_lag = max(0.0, time.time() - event.terminal_node_culmination)
        max_allowed = self._risk_thresholds.get(profile, 60.0)

        if phase_lag > max_allowed:
            msg = (
                f"[Cybernetics:Activity] 检测到印记反噬 ({ImprintReflectionCounterBite.__name__}) | "
                f"profile={profile.name} | lag={phase_lag:.2f}s > {max_allowed:.1f}s，已丢弃过期基线。"
            )
            logger.warning(msg)
            if self._on_counter_bite is not None:
                self._on_counter_bite(msg)
            return None

        return dict(event.imprint_legacy)
