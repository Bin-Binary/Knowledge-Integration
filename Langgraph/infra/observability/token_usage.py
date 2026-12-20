# infra/observability/token_usage.py（S1 usage 自采传感器：零外部依赖、异常自吞、按会话累计）
from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from infra.observability.context_vars import (
    _DEFAULT_LOG_DIR,
    get_current_branch,
    get_current_round,
    get_current_session_id,
    get_current_trace_id,
)

logger = logging.getLogger(__name__)

_DEFAULT_SESSION = "sess_unknown"
_MAX_SESSIONS = 256
_PROMPT_KEYS = ("prompt_tokens", "input_tokens")
_CACHED_KEYS = ("cached_tokens", "cache_read_input_tokens", "cache_read")
_COMPLETION_KEYS = ("completion_tokens", "output_tokens")
_JSONL_DIRNAME = "token_usage"

_usage_logger = logging.getLogger("agent.token_usage")


@dataclass
class _UsageCounters:
    """单会话 token 累计槽（prompt 为含缓存的全量输入）"""

    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0


def _as_int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _pick(mapping: Any, keys: Tuple[str, ...]) -> int:
    if not isinstance(mapping, Mapping):
        return 0
    for key in keys:
        if mapping.get(key) is not None:
            return _as_int(mapping.get(key))
    return 0


def _from_usage_dict(usage: Any) -> Tuple[int, int, int]:
    """从 usage 字典提取三元组；cached 缺失时降级为 0，且不得超过 prompt 总量"""
    if not isinstance(usage, Mapping):
        return 0, 0, 0
    prompt = _pick(usage, _PROMPT_KEYS)
    details = usage.get("prompt_tokens_details") or usage.get("input_token_details")
    cached = _pick(details, _CACHED_KEYS) or _pick(usage, _CACHED_KEYS)
    return prompt, min(cached, prompt), _pick(usage, _COMPLETION_KEYS)


def _llm_output_usage(payload: Any) -> Any:
    llm_output = getattr(payload, "llm_output", None)
    if isinstance(llm_output, Mapping):
        return llm_output.get("token_usage") or llm_output.get("usage")
    return None


def _response_metadata_usage(payload: Any) -> Any:
    meta = getattr(payload, "response_metadata", None)
    return meta.get("token_usage") if isinstance(meta, Mapping) else None


def extract_usage(payload: Any) -> Tuple[int, int, int]:
    """兼容 ChatResult / AIMessage / 结构化 raw 字典三种载荷形态"""
    if payload is None:
        return 0, 0, 0
    if isinstance(payload, Mapping):
        raw = payload.get("raw")
        if raw is not None and raw is not payload:
            return extract_usage(raw)
        return _from_usage_dict(
            payload.get("token_usage") or payload.get("usage") or payload.get("usage_metadata")
        )
    for triple in (
        _from_usage_dict(_llm_output_usage(payload)),
        _from_usage_dict(getattr(payload, "usage_metadata", None)),
        _from_usage_dict(_response_metadata_usage(payload)),
    ):
        if any(triple):
            return triple
    for gen in getattr(payload, "generations", None) or []:
        triple = _from_usage_dict(getattr(getattr(gen, "message", None), "usage_metadata", None))
        if any(triple):
            return triple
    return 0, 0, 0


class TokenUsageRecorder:
    """按 session_id（ContextVar）累计 usage 的进程内单例，供反思与归档读取"""

    _shared: Optional["TokenUsageRecorder"] = None
    _shared_lock = threading.Lock()

    def __init__(
        self,
        max_sessions: int = _MAX_SESSIONS,
        journal_dir: Optional[str] = None,
        emit_log: bool = True,
    ) -> None:
        self._max_sessions = max(1, int(max_sessions))
        self._counters: Dict[str, _UsageCounters] = {}
        self._lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._journal_dir = Path(journal_dir) if journal_dir else None
        self._emit_log = emit_log

    @classmethod
    def shared(cls) -> "TokenUsageRecorder":
        with cls._shared_lock:
            if cls._shared is None:
                cls._shared = cls(journal_dir=str(Path(_DEFAULT_LOG_DIR) / _JSONL_DIRNAME))
            return cls._shared

    def record(
        self,
        payload: Any,
        *,
        scene: str = "",
        session_id: Optional[str] = None,
        model: str = "",
    ) -> None:
        """采集入口：遥测失败绝不外抛，避免污染主链路；成功即落一行结构化 JSON 痕迹"""
        try:
            prompt, cached, completion = extract_usage(payload)
            if not (prompt or completion):
                return
            key = session_id or get_current_session_id() or _DEFAULT_SESSION
            with self._lock:
                slot = self._counters.setdefault(key, _UsageCounters())
                slot.prompt_tokens += prompt
                slot.cached_tokens += cached
                slot.completion_tokens += completion
                slot.calls += 1
                calls = slot.calls
                self._evict_locked()
            self._emit_line(
                key,
                {
                    "type": "token_usage",
                    "trace_id": get_current_trace_id(),
                    "session_id": key,
                    "branch": get_current_branch(),
                    "round": get_current_round(),
                    "scene": scene,
                    "model": model,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "cached_tokens": cached,
                    "session_calls": calls,
                },
            )
        except Exception:
            logger.debug("[TokenUsage] 采集失败已忽略 scene=%s", scene, exc_info=True)

    def _evict_locked(self) -> None:
        """容量保护：超上限时丢弃最早写入的会话槽（调用方已持锁）"""
        while len(self._counters) > self._max_sessions:
            self._counters.pop(next(iter(self._counters)))

    def snapshot(self, session_id: Optional[str] = None) -> Dict[str, int]:
        key = session_id or get_current_session_id() or _DEFAULT_SESSION
        with self._lock:
            slot = self._counters.get(key)
            if slot is None:
                return {"prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0, "calls": 0}
            return {
                "prompt_tokens": slot.prompt_tokens,
                "cached_tokens": slot.cached_tokens,
                "completion_tokens": slot.completion_tokens,
                "calls": slot.calls,
            }

    def reset(self, session_id: Optional[str] = None) -> None:
        key = session_id or get_current_session_id() or _DEFAULT_SESSION
        with self._lock:
            self._counters.pop(key, None)

    def economics(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        """S3 五指标：前三项由 usage 直接推导，后两项依赖棒级遥测与计价配置，未接入前置空"""
        snap = self.snapshot(session_id)
        prompt, cached, completion = (
            snap["prompt_tokens"],
            snap["cached_tokens"],
            snap["completion_tokens"],
        )
        miss = max(0, prompt - cached)
        return {
            "cache_hit_rate": round(cached / prompt, 4) if prompt else 0.0,
            "signal_noise_ratio": round(miss / completion, 4) if completion else None,
            "effective_yield_rate": None,
            "cost_per_step": None,
            "cold_start_density": None,
            "prompt_tokens": prompt,
            "cached_tokens": cached,
            "completion_tokens": completion,
            "llm_calls": snap["calls"],
            "pending_sources": ["棒级遥测(S2)", "计价配置"],
        }

    def finalize(
        self, session_id: Optional[str] = None, *, wall_ms: Optional[int] = None
    ) -> Dict[str, Any]:
        """会话收口汇总：产出可直接写入 _session_meta.json 的扁平指标，并落一条汇总痕迹"""
        key = session_id or get_current_session_id() or _DEFAULT_SESSION
        snap = self.snapshot(key)
        prompt, cached, completion, calls = (
            snap["prompt_tokens"],
            snap["cached_tokens"],
            snap["completion_tokens"],
            snap["calls"],
        )
        total = prompt + completion
        summary: Dict[str, Any] = {
            "tokens_prompt": prompt,
            "tokens_cached": cached,
            "tokens_completion": completion,
            "tokens_total": total,
            "llm_calls": calls,
            "cache_hit_rate": round(cached / prompt, 4) if prompt else 0.0,
            "avg_tokens_per_call": int(round(total / calls)) if calls else 0,
        }
        if wall_ms is not None:
            summary["wall_ms"] = int(wall_ms)
        if not calls:
            return summary
        self._emit_line(
            key,
            {"type": "session_summary", "session_id": key,
             "trace_id": get_current_trace_id(), **summary},
        )
        return summary

    def _emit_line(self, key: str, line: Dict[str, Any]) -> None:
        """单行 JSON 落痕：先写结构化日志（会话分流 handler 可收集），再按 session 追加 JSONL"""
        if self._emit_log:
            try:
                _usage_logger.info("[TokenUsage] %s", json.dumps(line, ensure_ascii=False, default=str))
            except Exception:
                pass
        self._append_jsonl(key, line)

    def _append_jsonl(self, key: str, line: Mapping[str, Any]) -> None:
        """持久化出口：按 session 切分文件，每次追加一行，句柄即开即关避免泄漏"""
        if self._journal_dir is None:
            return
        safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "_", key or _DEFAULT_SESSION) or _DEFAULT_SESSION
        try:
            path = self._journal_dir / f"{safe_sid}.jsonl"
            with self._io_lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as fp:
                    fp.write(json.dumps(dict(line), ensure_ascii=False, default=str) + "\n")
        except Exception:
            logger.debug("[TokenUsage] JSONL 落盘失败已忽略 session=%s", key, exc_info=True)


__all__ = ["TokenUsageRecorder", "extract_usage"]