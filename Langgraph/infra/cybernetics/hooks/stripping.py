# stripping.py
from __future__ import annotations

import logging
import time
from typing import Any

from infra.cybernetics.activity import resolve_risk_profile_name
from infra.cybernetics.hooks.registry import (
    CyberneticCallContext,
    CyberneticHook,
    CyberneticHookRegistry,
)
from infra.cybernetics.protocol import (
    CulminationTrigger,
    ProcessTyrannyInundation,
    TargetProcess,
)
from infra.cybernetics.snapshot import ExecutionCostSnapshot, ReducedEventSnapshot

logger = logging.getLogger(__name__)


@CyberneticHookRegistry.register("dimension_stripping")
class DimensionStrippingHook(CyberneticHook):
    """强制将 TargetProcess 坍缩冻结为不可变 ReducedEventSnapshot，记录物理代价并拦截过载异常"""

    def __init__(
        self,
        default_trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED,
        wrap_snapshot: bool = True,
    ) -> None:
        self._default_trigger = default_trigger
        self._wrap_snapshot = wrap_snapshot

    @staticmethod
    def _find_process(ctx: CyberneticCallContext) -> Any:
        """位置参数与关键字参数一并扫描，禁止只认位置参数导致关键字调用被误判为契约缺失"""
        for candidate in (*ctx.args, *ctx.kwargs.values()):
            if isinstance(candidate, TargetProcess):
                return candidate
        return None

    def before_call(self, ctx: CyberneticCallContext) -> None:
        if self._find_process(ctx) is None:
            raise TypeError(f"{ctx.func_name} 调用参数中未找到满足 TargetProcess 契约的资产对象")

    def after_call(self, ctx: CyberneticCallContext, result: Any) -> Any:
        latch_time = time.time()
        meta = ctx.control_meta
        start_ts = float(meta.get("start_time", ctx.start_time))
        cost_fact = ExecutionCostSnapshot(
            spatial_span=list(meta.get("traversed_nodes", [ctx.func_name])),
            temporal_span_seconds=max(0.0, latch_time - start_ts),
            energy_dissipation=dict(meta.get("hardware_metrics", {})),
        )
        trigger = meta.get("trigger", self._default_trigger)
        risk_name = str(meta.get("risk_profile_name") or "") or resolve_risk_profile_name(
            getattr(self._find_process(ctx), "control_risk_profile", None)
        )

        logger.debug(
            "[Cybernetics:DimensionStripping] 过程冻结坍缩完成 | func=%s | trigger=%s | risk=%s | elapsed=%.4fs",
            ctx.func_name,
            trigger.name,
            risk_name,
            cost_fact.temporal_span_seconds,
        )
        if not self._wrap_snapshot:
            return result
        return ReducedEventSnapshot(
            resultant_state=result,
            cost_fact=cost_fact,
            trigger=trigger,
            terminal_node_culmination=latch_time,
            imprint_legacy=dict(meta.get("imprint_legacy", {})),
            risk_profile_name=risk_name,
        )

    def on_error(self, ctx: CyberneticCallContext, exc: Exception) -> None:
        _ = ctx
        if type(exc).__name__ == "GraphInterrupt":
            raise exc
        raise ProcessTyrannyInundation(
            f"受控过程在降维剪切阶段发生过载或异常中断: {exc}"
        ) from exc