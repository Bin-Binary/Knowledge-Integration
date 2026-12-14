# /components/internal_knowledge/memory/session_pool.py
from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Union

from components.internal_knowledge.storage.local_markdown_storage import LocalMarkdownStorage
from infra.maintenance.session_gc import SESSION_META_FILENAME

_SAFE_SESSION_RE = re.compile(r"[^a-zA-Z0-9_-]")


class SessionVaultPool:
    """线程安全的会话级工作记忆存储池（按 session_id 隔离 vault_root）"""

    def __init__(
        self,
        runtime_root: Union[str, Path] = "./data/runtime_memory",
        max_cached: int = 128,
        index_cache_max: int = 512,
    ) -> None:
        self._root = Path(runtime_root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_cached = max(8, max_cached)
        self._index_cache_max = index_cache_max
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
                # 已持锁，必须走不加锁的内部方法，避免非可重入锁自死锁
                self._drop_cache_locked(next(iter(self._cache)))
            storage = LocalMarkdownStorage(
                vault_root=self._root / safe_sid,
                top_k=10,
                index_cache_max=self._index_cache_max,
            )
            self._cache[safe_sid] = storage
            return storage

    def update_session_meta(self, session_id: str, **fields: Any) -> None:
        """合并写入会话级元数据小文件：GC 分档与归档指标共用同一载体。

        以合并语义写入，新增指标字段（如 task_type / rounds_used）无需改动本方法。
        """
        safe_sid = self.sanitize_id(session_id)
        meta_path = self._root / safe_sid / SESSION_META_FILENAME
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        existing: Dict[str, Any] = {}
        if meta_path.is_file():
            try:
                existing = json.loads(meta_path.read_text(encoding="utf-8")) or {}
            except (OSError, json.JSONDecodeError):
                existing = {}
        existing.update({k: v for k, v in fields.items() if v is not None})
        meta_path.write_text(
            json.dumps(existing, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )

    def declare_risk_profile(self, session_id: str, risk_profile: str) -> None:
        """声明会话时效风险档位，供 GC 分档过期"""
        self.update_session_meta(session_id, risk_profile=str(risk_profile))

    def _drop_cache_locked(self, safe_sid: str) -> bool:
        """仅从内存缓存移除单个会话 storage（调用方须已持锁，绝不触碰磁盘）"""
        return self._cache.pop(safe_sid, None) is not None

    def evict_cache_only(self, session_id: Optional[str] = None) -> bool:
        """仅驱逐内存中的 storage 实例，绝不触碰磁盘文件。

        GC / TTL 删除磁盘是独立流程，二者不可混用，避免缓存驱逐误删用户数据。
        """
        if session_id is None:
            return False
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            return self._drop_cache_locked(safe_sid)

    def cached_sessions(self) -> Dict[str, LocalMarkdownStorage]:
        """当前常驻内存的会话 storage 快照（供指标与诊断使用）"""
        with self._lock:
            return dict(self._cache)

    def cleanup(self, session_id: str) -> None:
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            self._cache.pop(safe_sid, None)
        target = self._root / safe_sid
        if target.exists() and target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
