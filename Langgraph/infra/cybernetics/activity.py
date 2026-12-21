# infra/cybernetics/activity.py
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

from infra.cybernetics.models import ReducedEventSnapshot
from infra.cybernetics.protocol import (
    DEFAULT_RISK_PROFILE_NAME,
    ControlRiskProfile,
    CulminationTrigger,
    GovernorActivity,
    ImprintReflectionCounterBite,
    OperationalMotive,
    ReducedEvent,
    TargetProcess,
)

logger = logging.getLogger(__name__)

DEFAULT_RISK_THRESHOLDS: Dict[ControlRiskProfile, float] = {
    ControlRiskProfile.IMMUNE_OR_STATIC: 86400.0,
    ControlRiskProfile.PARAMETRIC_DYNAMIC: 1800.0,
    ControlRiskProfile.HIGHLY_COMPRESSED: 60.0,
}

BASELINE_TTL_SECONDS: Dict[str, float] = {
    "HIGHLY_COMPRESSED": 300.0,
    "PARAMETRIC_DYNAMIC": 1800.0,
    "IMMUNE_OR_STATIC": 86400.0,
}

DEFAULT_BASELINE_TTL_SECONDS: float = 1800.0

LATCHED_AT_KEY = "_latched_at"
RISK_PROFILE_KEY = "_risk_profile"


def resolve_risk_profile_name(profile: Any) -> str:
    """跨枚举兼容解析：只认 `.name` 与合法档位名，严禁对 `PlanRiskProfile`/`ControlRiskProfile` 用 `==` 比较。"""
    if profile is None:
        return DEFAULT_RISK_PROFILE_NAME
    name = getattr(profile, "name", None)
    if isinstance(name, str) and name:
        return name
    raw = str(profile).strip()
    if raw in ControlRiskProfile.__members__:
        return raw
    return DEFAULT_RISK_PROFILE_NAME


class BaseGovernorActivity(GovernorActivity):
    """[# Activity] 标准调控基类：赋予编排器或调度器原生的维度剪切与基线重注入主权"""

    def __init__(
        self,
        *,
        motive: OperationalMotive = OperationalMotive.SUSTAIN_DYNAMIC_BALANCE,
        ttl_by_risk: Optional[Mapping[str, float]] = None,
        risk_thresholds: Optional[Mapping[Any, float]] = None,
        on_counter_bite: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._motive = motive
        self._on_counter_bite = on_counter_bite
        resolved_ttl: Dict[str, float] = dict(BASELINE_TTL_SECONDS)
        if risk_thresholds:
            for key, value in risk_thresholds.items():
                resolved_ttl[resolve_risk_profile_name(key)] = float(value)
        if ttl_by_risk:
            for key, value in ttl_by_risk.items():
                resolved_ttl[str(key)] = float(value)
        self._ttl_by_risk: Dict[str, float] = resolved_ttl
        self._risk_thresholds: Dict[ControlRiskProfile, float] = {
            ControlRiskProfile.__members__.get(name, ControlRiskProfile.PARAMETRIC_DYNAMIC): value
            for name, value in resolved_ttl.items()
        }

    @property
    def operational_motive(self) -> OperationalMotive:
        return self._motive

    @property
    def ttl_by_risk(self) -> Dict[str, float]:
        return dict(self._ttl_by_risk)

    def strip_dimension(
        self,
        process: TargetProcess,
        *,
        trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED,
        resultant_state: Any = "compacted",
        imprint_override: Optional[Dict[str, Any]] = None,
        spatial_span: Optional[Sequence[str]] = None,
        start_time: Optional[float] = None,
        energy_dissipation: Optional[Dict[str, Any]] = None,
        imprint_legacy: Optional[Dict[str, Any]] = None,
    ) -> ReducedEventSnapshot:
        """把待剪切认知过程坍缩为不可变事件快照（同时兼容历史 cost 事实入参）"""
        if not isinstance(process, TargetProcess):
            raise TypeError(f"受控对象必须满足 TargetProcess 契约，实际收到: {type(process)}")

        latch_time = time.time()
        origin_ts = start_time if start_time is not None else process.chronological_gradient_latch_time
        risk_name = resolve_risk_profile_name(getattr(process, "control_risk_profile", None))

        merged: Dict[str, Any] = dict(getattr(process, "summary_payload", None) or {})
        if imprint_override:
            merged.update(imprint_override)
        if imprint_legacy:
            merged.update(imprint_legacy)

        merged[LATCHED_AT_KEY] = latch_time
        merged[RISK_PROFILE_KEY] = risk_name
        merged.setdefault("_spatial_span", list(spatial_span or [type(self).__name__]))
        merged.setdefault("_temporal_span_seconds", max(0.0, latch_time - origin_ts))
        if energy_dissipation:
            merged.setdefault("_energy_dissipation", dict(energy_dissipation))

        claimed = merged.get("claimed_written_files") or merged.get("verified_files") or ()
        if isinstance(claimed, str):
            claimed = (claimed,)
        claimed_files = tuple(str(item) for item in claimed)

        return ReducedEventSnapshot(
            terminal_node_culmination=latch_time,
            resultant_state=resultant_state,
            imprint_legacy=merged,
            trigger=trigger,
            risk_profile_name=risk_name,
            claimed_written_files=claimed_files,
        )

    def reinject_baseline(
        self,
        event: ReducedEvent,
        *,
        now: Optional[float] = None,
        raise_on_expired: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """校验事件印记时效：过期即反噬（返回 None 或抛 ImprintReflectionCounterBite）"""
        if not isinstance(event, ReducedEvent):
            raise TypeError(f"输入基线必须满足 ReducedEvent 契约，实际收到: {type(event)}")

        current_ts = now if now is not None else time.time()
        elapsed = current_ts - event.terminal_node_culmination
        risk_name = self._resolve_event_risk_name(event)
        ttl = float(self._ttl_by_risk.get(risk_name, DEFAULT_BASELINE_TTL_SECONDS))

        if elapsed > ttl:
            msg = (
                f"[Cybernetics:Activity] 检测到印记反噬 ({ImprintReflectionCounterBite.__name__}) | "
                f"profile={risk_name} | lag={elapsed:.2f}s > {ttl:.1f}s，已丢弃过期基线。"
            )
            logger.warning(msg)
            if self._on_counter_bite is not None:
                self._on_counter_bite(msg)
            if raise_on_expired:
                raise ImprintReflectionCounterBite(msg)
            return None

        return dict(event.imprint_legacy)

    @staticmethod
    def _resolve_event_risk_name(event: ReducedEvent) -> str:
        imprint = getattr(event, "imprint_legacy", None) or {}
        if isinstance(imprint, Mapping):
            name = imprint.get(RISK_PROFILE_KEY)
            if name:
                return str(name)
        declared = getattr(event, "risk_profile_name", None)
        if declared:
            return str(declared)
        state = getattr(event, "resultant_state", None)
        profile = getattr(state, "control_risk_profile", None)
        if profile is not None:
            return resolve_risk_profile_name(profile)
        return DEFAULT_RISK_PROFILE_NAME


__all__ = [
    "BASELINE_TTL_SECONDS",
    "BaseGovernorActivity",
    "DEFAULT_BASELINE_TTL_SECONDS",
    "DEFAULT_RISK_PROFILE_NAME",
    "DEFAULT_RISK_THRESHOLDS",
    "resolve_risk_profile_name",
]