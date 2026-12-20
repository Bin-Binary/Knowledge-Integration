# infra/observability/legacy_context.py（观测门面：上下文 / 日志装配 / 执行日志装饰器）
"""兼容门面：上下文与日志装配实现已拆分至 context_vars.py 与 log_setup.py，此处保留统一导入面。

拆分动机：单文件行数红线内收敛，并让「接力熔断」与「真实失败」在日志级别上可区分。
"""
from __future__ import annotations

import functools
import inspect
import logging
import time
from typing import Any, Callable, Optional

from infra.observability.context_vars import (
    _DEFAULT_LOG_DIR,
    _session_id_var,
    _stream_queue_var,
    _tenant_id_var,
    _trace_id_var,
    _user_id_var,
    _verbose_var,
    bind_observability_context,
    emit_component_status,
    get_current_session_id,
    get_current_tenant_id,
    get_current_trace_id,
    get_current_user_id,
    is_verbose_enabled,
    reset_observability_context,
    set_global_verbose,
)
from infra.observability.log_setup import (
    ContextAndSanitizeFilter,
    SessionRoutingFileHandler,
    setup_global_observability_logging,
)

_RELAY_FUSE_SUFFIX = "RelaySignal"
_RELAY_FUSE_TYPES: tuple[str, ...] = ("GraphInterrupt", "Interrupt")


def is_relay_fuse(exc: BaseException) -> bool:
    """接力熔断识别：按类型名命名约定判定，避免观测层反向依赖业务异常模块"""
    name = type(exc).__name__
    return name.endswith(_RELAY_FUSE_SUFFIX) or name in _RELAY_FUSE_TYPES


def _log_failure(logger: logging.Logger, op: str, exc: BaseException, elapsed_ms: float) -> None:
    """失败分级记账：熔断记 WARNING（无堆栈），真实异常记 ERROR（带堆栈）"""
    if is_relay_fuse(exc):
        logger.warning(
            f"[{op}] relay fuse after {elapsed_ms:.1f}ms | reason={type(exc).__name__}"
            f" | trigger={getattr(exc, 'trigger', 'unknown')}"
        )
        return
    logger.error(f"[{op}] failed after {elapsed_ms:.1f}ms | error={exc}", exc_info=True)


def log_execution(operation_name: Optional[str] = None, level: int = logging.INFO):
    def decorator(func: Callable) -> Callable:
        if inspect.isasyncgenfunction(func):
            return func

        logger = logging.getLogger(func.__module__)
        op = operation_name or func.__qualname__

        @functools.wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            logger.log(level, f"[{op}] started.")
            try:
                result = await func(*args, **kwargs)
                logger.log(level, f"[{op}] succeeded in {(time.perf_counter() - start) * 1000:.1f}ms.")
                return result
            except Exception as exc:
                _log_failure(logger, op, exc, (time.perf_counter() - start) * 1000)
                raise

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            logger.log(level, f"[{op}] started.")
            try:
                result = func(*args, **kwargs)
                logger.log(level, f"[{op}] succeeded in {(time.perf_counter() - start) * 1000:.1f}ms.")
                return result
            except Exception as exc:
                _log_failure(logger, op, exc, (time.perf_counter() - start) * 1000)
                raise

        return async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper

    return decorator


__all__ = [
    "ContextAndSanitizeFilter",
    "SessionRoutingFileHandler",
    "bind_observability_context",
    "emit_component_status",
    "get_current_session_id",
    "get_current_tenant_id",
    "get_current_trace_id",
    "get_current_user_id",
    "is_relay_fuse",
    "is_verbose_enabled",
    "log_execution",
    "reset_observability_context",
    "set_global_verbose",
    "setup_global_observability_logging",
]