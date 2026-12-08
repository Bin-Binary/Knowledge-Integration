# /components/internal_knowledge/memory/session_pool.py
from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path
from typing import Dict, Union

from components.internal_knowledge.storage.local_markdown_storage import LocalMarkdownStorage

_SAFE_SESSION_RE = re.compile(r"[^a-zA-Z0-9_-]")


class SessionVaultPool:
    """线程安全的会话级工作记忆存储池（按 session_id 隔离 vault_root）"""

    def __init__(self, runtime_root: Union[str, Path] = "./data/runtime_memory", max_cached: int = 128) -> None:
        self._root = Path(runtime_root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_cached = max(8, max_cached)
        self._lock = threading.Lock()
        self._cache: Dict[str, LocalMarkdownStorage] = {}

    @staticmethod
    def sanitize_id(session_id: str) -> str:
        clean = _SAFE_SESSION_RE.sub("_", (session_id or "").strip())
        return clean[:80] if clean else "default_session"

    def get(self, session_id: str) -> LocalMarkdownStorage:
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            if safe_sid in self._cache:
                return self._cache[safe_sid]
            if len(self._cache) >= self._max_cached:
                self._cache.pop(next(iter(self._cache)), None)
            storage = LocalMarkdownStorage(vault_root=self._root / safe_sid, top_k=10)
            self._cache[safe_sid] = storage
            return storage

    def cleanup(self, session_id: str) -> None:
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            self._cache.pop(safe_sid, None)
        target = self._root / safe_sid
        if target.exists() and target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
