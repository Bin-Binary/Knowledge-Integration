# infra/cybernetics/pipeline.py
from __future__ import annotations

import functools
import inspect
from typing import Any, Callable, Dict, Optional, TypeVar

from infra.cybernetics.hooks import CyberneticCallContext, CyberneticHookRegistry
from infra.cybernetics.protocol import ControlRiskProfile, CulminationTrigger

F = TypeVar("F", bound=Callable[..., Any])


def governed_by(
    *hook_ids: str,
    hook_options: Optional[Dict[str, Any]] = None,
) -> Callable[[F], F]:
    """声明式控制论治理装饰器：按顺序组合插件化切面，自动适配同步与异步方法"""
    hooks = CyberneticHookRegistry.build_pipeline(hook_ids, hook_options)

    def _prepare(func_name: str, args: tuple[Any, ...], kwargs: Dict[str, Any]) -> CyberneticCallContext:
        meta = kwargs.pop("_control_meta", None) or {}
        ctx = CyberneticCallContext(func_name=func_name, args=args, kwargs=kwargs, control_meta=meta)
        for h in hooks:
            h.before_call(ctx)
            if ctx.short_circuit:
                break
        return ctx

    def _finalize(ctx: CyberneticCallContext, res: Any) -> Any:
        out = res
        for h in reversed(hooks):
            out = h.after_call(ctx, out)
        return out

    def _handle_exc(ctx: CyberneticCallContext, exc: Exception) -> None:
        for h in reversed(hooks):
            h.on_error(ctx, exc)

    def decorator(func: F) -> F:
        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                ctx = _prepare(func.__qualname__, args, kwargs)
                if ctx.short_circuit:
                    return ctx.short_circuit_value
                try:
                    return _finalize(ctx, await func(*ctx.args, **ctx.kwargs))
                except Exception as exc:
                    _handle_exc(ctx, exc)

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            ctx = _prepare(func.__qualname__, args, kwargs)
            if ctx.short_circuit:
                return ctx.short_circuit_value
            try:
                return _finalize(ctx, func(*ctx.args, **ctx.kwargs))
            except Exception as exc:
                _handle_exc(ctx, exc)

        return sync_wrapper  # type: ignore[return-value]

    return decorator


def dimension_stripping_phase(
    default_trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED,
    wrap_snapshot: bool = True,
) -> Callable[[F], F]:
    return governed_by(
        "dimension_stripping",
        hook_options={"dimension_stripping": {"default_trigger": default_trigger, "wrap_snapshot": wrap_snapshot}},
    )


def baseline_reinjection_phase(
    custom_risk_thresholds: Optional[Dict[ControlRiskProfile, float]] = None,
    on_counter_bite: Optional[Callable[[str], None]] = None,
) -> Callable[[F], F]:
    return governed_by(
        "baseline_reinjection",
        hook_options={"baseline_reinjection": {"thresholds": custom_risk_thresholds, "on_counter_bite": on_counter_bite}},
    )

def dimension_stripping_phase(
    default_trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED,
    wrap_snapshot: bool = True,
) -> Callable[[F], F]:
    return governed_by(
        "dimension_stripping",
        hook_options={
            "dimension_stripping": {
                "default_trigger": default_trigger,
                "wrap_snapshot": wrap_snapshot,
            }
        },
    )


def baseline_reinjection_phase(
    custom_risk_thresholds: Optional[Dict[ControlRiskProfile, float]] = None,
    on_counter_bite: Optional[Callable[[str], None]] = None,
) -> Callable[[F], F]:
    return governed_by(
        "baseline_reinjection",
        hook_options={
            "baseline_reinjection": {
                "thresholds": custom_risk_thresholds,
                "on_counter_bite": on_counter_bite,
            }
        },
    )
