# infra/observability/context_vars.py（协程安全可观测上下文：纯 ContextVar 读写，零 IO）
from __future__ import annotations

import asyncio
import contextvars
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

_GLOBAL_VERBOSE_DEFAULT: bool = False

_trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="tr_none")
_session_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="sess_none")
_verbose_var: contextvars.ContextVar[Optional[bool]] = contextvars.ContextVar("is_verbose", default=None)
_stream_queue_var: contextvars.ContextVar[Optional[asyncio.Queue[Dict[str, Any]]]] = contextvars.ContextVar(
    "agent_stream_queue", default=None
)
_tenant_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("tenant_id", default=None)
_user_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("user_id", default=None)
_branch_var: contextvars.ContextVar[str] = contextvars.ContextVar("branch", default="")
_round_var: contextvars.ContextVar[int] = contextvars.ContextVar("round", default=0)

# 锚定至 Langgraph/ 的同级 workspace/data/logs，不受启动目录 CWD 影响
_DEFAULT_LOG_DIR = str(
    (Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "data" / "logs").resolve()
)


def set_global_verbose(enabled: bool) -> None:
    """全局日志详尽开关：由日志初始化入口写入，避免跨模块直接改写模块私有状态"""
    global _GLOBAL_VERBOSE_DEFAULT
    _GLOBAL_VERBOSE_DEFAULT = bool(enabled)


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


def get_current_branch() -> str:
    """当前 LLM 调用的分支标签（如 deepagent worker 名 / 规划器名），未绑定返回空串"""
    return _branch_var.get()


def get_current_round() -> int:
    """当前 LLM 调用所属推理轮次，未绑定返回 0"""
    return _round_var.get()


def bind_call_context(branch: str, round_no: int) -> Tuple[contextvars.Token, contextvars.Token]:
    """在单次 LLM 调用前绑定 branch/round，供 Token 遥测落痕做步骤级归因"""
    return _branch_var.set(str(branch or "")), _round_var.set(int(round_no or 0))


def reset_call_context(tokens: Tuple[contextvars.Token, contextvars.Token]) -> None:
    """单次 LLM 调用结束后无损还原 branch/round"""
    _branch_var.reset(tokens[0])
    _round_var.reset(tokens[1])


def bind_observability_context(
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    is_verbose: Optional[bool] = None,
    stream_queue: Optional[asyncio.Queue[Dict[str, Any]]] = None,
    tenant_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Tuple[contextvars.Token, ...]:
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


__all__ = [
    "_DEFAULT_LOG_DIR",
    "_session_id_var",
    "_stream_queue_var",
    "_tenant_id_var",
    "_trace_id_var",
    "_user_id_var",
    "_verbose_var",
    "bind_call_context",
    "bind_observability_context",
    "emit_component_status",
    "get_current_branch",
    "get_current_session_id",
    "get_current_tenant_id",
    "get_current_round",
    "get_current_trace_id",
    "get_current_user_id",
    "is_verbose_enabled",
    "reset_call_context",
    "reset_observability_context",
    "set_global_verbose",
]