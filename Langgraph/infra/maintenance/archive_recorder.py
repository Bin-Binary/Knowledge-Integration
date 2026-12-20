# /infra/maintenance/archive_recorder.py
"""会话归档指标落库实现（D4）：契约抽象 + 默认 JSONL 实现，供 session_gc 依赖倒置注入"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Mapping, Protocol, runtime_checkable


@runtime_checkable
class SessionArchiveRecorder(Protocol):
    """归档指标落库契约：实现方决定落到 JSONL / 统计库 / 远端均可"""

    def record(self, summary: Mapping[str, Any]) -> None:
        ...


class JsonlArchiveRecorder:
    """默认归档实现：按行追加 JSON，进程内加锁保证多线程写不交错"""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(self, summary: Mapping[str, Any]) -> None:
        line = json.dumps(dict(summary), ensure_ascii=False, default=str)
        with self._lock:
            with self._path.open("a", encoding="utf-8") as fp:
                fp.write(line + "\n")


__all__ = ["JsonlArchiveRecorder", "SessionArchiveRecorder"]