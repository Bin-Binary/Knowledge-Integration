# infra/observability/legacy_context.py（纯通用日志、实时遥测与观测基础设施，零业务耦合）
import asyncio
import contextvars
import functools
import inspect
import logging
import re
import time
import uuid
from collections import OrderedDict
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Callable, Dict, Optional

# ==========================================
# 1. 全局默认配置与协程安全上下文
# ==========================================
_GLOBAL_VERBOSE_DEFAULT: bool = False

_trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="tr_none")
_session_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="sess_none")
_verbose_var: contextvars.ContextVar[Optional[bool]] = contextvars.ContextVar("is_verbose", default=None)
_stream_queue_var: contextvars.ContextVar[Optional[asyncio.Queue[Dict[str, Any]]]] = contextvars.ContextVar(
    "agent_stream_queue", default=None
)
_tenant_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("tenant_id", default=None)
_user_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("user_id", default=None)

# 锚定至 Langgraph/ 的同级 workspace/data/logs，不受启动目录 CWD 影响
_DEFAULT_LOG_DIR = str(
    (Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "data" / "logs").resolve()
)


class SessionRoutingFileHandler(logging.Handler):
    """按当前 ContextVar 的 session_id 自动将单次会话轨迹落盘到独立文件（带 LRU 句柄防泄漏）"""

    def __init__(self, session_log_dir: Path, max_open_files: int = 64) -> None:
        super().__init__()
        self._dir = session_log_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self._max_open = max_open_files
        self._handles: OrderedDict[str, Any] = OrderedDict()

    def emit(self, record: logging.LogRecord) -> None:
        sid = getattr(record, "session_id", None) or _session_id_var.get()
        if not sid or sid in ("sess_none", "sess_unknown", "sess_gateway"):
            return

        safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "_", sid)
        try:
            msg = self.format(record)
            with self.lock:
                fp = self._handles.get(safe_sid)
                if fp is None:
                    if len(self._handles) >= self._max_open:
                        _, old_fp = self._handles.popitem(last=False)
                        old_fp.close()
                    fp = open(self._dir / f"{safe_sid}.log", mode="a", encoding="utf-8")
                    self._handles[safe_sid] = fp
                else:
                    self._handles.move_to_end(safe_sid)

                fp.write(msg + "\n")
                fp.flush()
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        with self.lock:
            for fp in self._handles.values():
                try:
                    fp.close()
                except Exception:
                    pass
            self._handles.clear()
        super().close()


def is_verbose_enabled() -> bool:
    """优先取当前请求的动态覆盖值，否则回退到全局 ServerConfig 设置"""
    req_override = _verbose_var.get()
    return req_override if req_override is not None else _GLOBAL_VERBOSE_DEFAULT


def get_current_trace_id() -> str:
    return _trace_id_var.get()


def get_current_session_id() -> str:
    return _session_id_var.get()


def get_current_tenant_id() -> Optional[str]:
    """当前请求的租户标识（L3 复合身份键左半部分；未绑定返回 None）"""
    return _tenant_id_var.get()


def get_current_user_id() -> Optional[str]:
    """当前请求的用户标识（L3 复合身份键右半部分；未绑定返回 None，禁止回退到 session_id）"""
    return _user_id_var.get()


def bind_observability_context(
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    is_verbose: Optional[bool] = None,
    stream_queue: Optional[asyncio.Queue[Dict[str, Any]]] = None,
    tenant_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> tuple[contextvars.Token, ...]:
    """在请求或任务入口统一绑定全链路可观测上下文（追踪 ID、日志级别、身份键与可选流式遥测队列）"""
    tid = trace_id or f"tr_{uuid.uuid4().hex[:12]}"
    sid = session_id or "sess_unknown"
    return (
        _trace_id_var.set(tid),
        _session_id_var.set(sid),
        _verbose_var.set(is_verbose),
        _stream_queue_var.set(stream_queue),
        _tenant_id_var.set(tenant_id),
        _user_id_var.set(user_id),
    )


def reset_observability_context(tokens: tuple) -> None:
    """请求或任务结束时统一无损重置全部上下文（兼容旧的 4 元组调用点）"""
    t1, t2, t3, t4 = tokens[:4]
    _trace_id_var.reset(t1)
    _session_id_var.reset(t2)
    _verbose_var.reset(t3)
    _stream_queue_var.reset(t4)
    if len(tokens) >= 6:
        _tenant_id_var.reset(tokens[4])
        _user_id_var.reset(tokens[5])


def emit_component_status(
    message: str,
    *,
    phase: str = "running",
    **extra: Any,
) -> None:
    """实时遥测状态发射器"""
    queue = _stream_queue_var.get()
    if queue is not None and message:
        payload: Dict[str, Any] = {
            "type": "component_status",
            "phase": phase,
            "message": message,
        }
        if extra:
            payload.update(extra)
        queue.put_nowait(payload)



# ==========================================
# 2. 全局日志注入与脱敏过滤器
# ==========================================
class ContextAndSanitizeFilter(logging.Filter):
    """自动注入 trace_id/session_id，并对密钥、内网 IP 及非 verbose 载荷脱敏"""

    SENSITIVE_PATTERNS = [
        (re.compile(r"(Bearer\s+)[A-Za-z0-9\-\._~\+\/]+=*", re.IGNORECASE), r"\1***"),
        (re.compile(r"(sk-[a-zA-Z0-9]{10,})"), r"sk-***"),
        (re.compile(r"\b(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})\b"), r"[INTERNAL_IP]"),
    ]
    PAYLOAD_PATTERN = re.compile(r"(<raw_payload>.*?</raw_payload>)", re.DOTALL)

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = _trace_id_var.get()
        record.session_id = _session_id_var.get()

        msg = record.getMessage()
        for pattern, replacement in self.SENSITIVE_PATTERNS:
            msg = pattern.sub(replacement, msg)

        if not is_verbose_enabled():
            msg = self.PAYLOAD_PATTERN.sub("[REDACTED_PAYLOAD]", msg)
            record.exc_info = None
            record.exc_text = None

        record.msg = msg
        record.args = ()
        return True


def setup_global_observability_logging(
    log_level: str = "info",
    enable_verbose: bool = False,
    log_dir: str = _DEFAULT_LOG_DIR,
    backup_days: int = 14,
) -> None:
    """对接 ServerConfig 初始化全局日志格式、脱敏过滤器与双层文件落盘"""
    global _GLOBAL_VERBOSE_DEFAULT
    _GLOBAL_VERBOSE_DEFAULT = enable_verbose

    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | [%(trace_id)s] | [%(session_id)s] | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if not any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in root_logger.handlers
    ):
        root_logger.addHandler(logging.StreamHandler())

    if not any(getattr(h, "_is_agent_file_handler", False) for h in root_logger.handlers):
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)

        all_file_handler = TimedRotatingFileHandler(
            filename=str(log_path / "agent.log"),
            when="midnight",
            interval=1,
            backupCount=backup_days,
            encoding="utf-8",
        )
        all_file_handler.suffix = "%Y-%m-%d"
        all_file_handler._is_agent_file_handler = True
        root_logger.addHandler(all_file_handler)

        err_file_handler = TimedRotatingFileHandler(
            filename=str(log_path / "agent.error.log"),
            when="midnight",
            interval=1,
            backupCount=backup_days,
            encoding="utf-8",
        )
        err_file_handler.setLevel(logging.ERROR)
        err_file_handler.suffix = "%Y-%m-%d"
        err_file_handler._is_agent_file_handler = True
        root_logger.addHandler(err_file_handler)

        session_handler = SessionRoutingFileHandler(session_log_dir=log_path / "sessions")
        session_handler._is_agent_file_handler = True
        root_logger.addHandler(session_handler)

    for handler in root_logger.handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(f, ContextAndSanitizeFilter) for f in handler.filters):
            handler.addFilter(ContextAndSanitizeFilter())


# ==========================================
# 3. 纯通用执行日志装饰器（只记录耗时与错误，原样抛出异常）
# ==========================================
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
                elapsed_ms = (time.perf_counter() - start) * 1000
                logger.log(level, f"[{op}] succeeded in {elapsed_ms:.1f}ms.")
                return result
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000
                logger.error(f"[{op}] failed after {elapsed_ms:.1f}ms | error={exc}", exc_info=True)
                raise

        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            logger.log(level, f"[{op}] started.")
            try:
                result = func(*args, **kwargs)
                elapsed_ms = (time.perf_counter() - start) * 1000
                logger.log(level, f"[{op}] succeeded in {elapsed_ms:.1f}ms.")
                return result
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000
                logger.error(f"[{op}] failed after {elapsed_ms:.1f}ms | error={exc}", exc_info=True)
                raise

        return async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper

    return decorator
