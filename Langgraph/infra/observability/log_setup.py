# infra/observability/log_setup.py（全局日志注入、脱敏过滤器与会话分流落盘，纯通用基础设施）
from __future__ import annotations

import logging
import re
from collections import OrderedDict
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Dict, Optional

from infra.observability.context_vars import (
    _DEFAULT_LOG_DIR,
    _session_id_var,
    _trace_id_var,
    is_verbose_enabled,
    set_global_verbose,
)

_INACTIVE_SESSION_IDS: tuple[str, ...] = ("sess_none", "sess_unknown", "sess_gateway")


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
        if not sid or sid in _INACTIVE_SESSION_IDS:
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


def _has_stream_handler(root_logger: logging.Logger) -> bool:
    return any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in root_logger.handlers
    )


def _rotating_handler(filename: str, backup_days: int, level: Optional[int] = None) -> TimedRotatingFileHandler:
    """按天切割的落盘句柄：错误分流文件单独设置级别"""
    handler = TimedRotatingFileHandler(
        filename=filename, when="midnight", interval=1, backupCount=backup_days, encoding="utf-8"
    )
    handler.suffix = "%Y-%m-%d"
    handler._is_agent_file_handler = True
    if level is not None:
        handler.setLevel(level)
    return handler


def _install_file_handlers(root_logger: logging.Logger, log_dir: str, backup_days: int) -> None:
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    root_logger.addHandler(_rotating_handler(str(log_path / "agent.log"), backup_days))
    root_logger.addHandler(
        _rotating_handler(str(log_path / "agent.error.log"), backup_days, level=logging.ERROR)
    )
    session_handler = SessionRoutingFileHandler(session_log_dir=log_path / "sessions")
    session_handler._is_agent_file_handler = True
    root_logger.addHandler(session_handler)


def setup_global_observability_logging(
    log_level: str = "info",
    enable_verbose: bool = False,
    log_dir: str = _DEFAULT_LOG_DIR,
    backup_days: int = 14,
) -> None:
    """对接 ServerConfig 初始化全局日志格式、脱敏过滤器与双层文件落盘"""
    set_global_verbose(enable_verbose)

    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | [%(trace_id)s] | [%(session_id)s] | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if not _has_stream_handler(root_logger):
        root_logger.addHandler(logging.StreamHandler())

    if not any(getattr(h, "_is_agent_file_handler", False) for h in root_logger.handlers):
        _install_file_handlers(root_logger, log_dir, backup_days)

    for handler in root_logger.handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(f, ContextAndSanitizeFilter) for f in handler.filters):
            handler.addFilter(ContextAndSanitizeFilter())


__all__ = [
    "ContextAndSanitizeFilter",
    "SessionRoutingFileHandler",
    "setup_global_observability_logging",
]