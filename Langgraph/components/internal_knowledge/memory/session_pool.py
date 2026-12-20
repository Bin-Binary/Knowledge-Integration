# /components/internal_knowledge/memory/session_pool.py
"""会话级瞬态工作记忆池：独立轻量化平铺存储，物理隔离于全局 frame_vault。"""
from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.storage.information_archive import (
    information_path,
    load_informations,
    render_information,
    search_information_ids,
)
from infra.maintenance.session_meta import SESSION_META_FILENAME

_SAFE_SESSION_RE = re.compile(r"[^a-zA-Z0-9_-]")
MAX_SESSION_ID_CHARS = 80
DEFAULT_SESSION_ID = "default_session"
MIN_CACHED_FLOOR = 8
NOTES_DIR_NAME = "notes"


class SessionFlatStore:
    """单会话平铺原文存储：仅 notes/*.md，不建 frames/ 与框架索引，天然与全局库隔离"""

    def __init__(self, root: Union[str, Path]) -> None:
        self._root = Path(root)
        self._notes_dir = self._root / NOTES_DIR_NAME
        self._notes_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        return self._root

    def save_informations(self, infos: Sequence[Information]) -> List[str]:
        """幂等写入 notes/<safe_info_id>.md，返回落盘路径列表"""
        paths: List[str] = []
        with self._lock:
            for info in infos:
                path = information_path(self._notes_dir, info.info_id)
                path.write_text(render_information(info), encoding="utf-8")
                paths.append(str(path))
        return paths

    def load_informations(self, info_ids: Sequence[str]) -> List[Information]:
        """按主键批量水合原文切片（缺失项静默跳过）"""
        with self._lock:
            return load_informations(self._notes_dir, info_ids)

    def search_informations(self, query: str, top_k: int) -> List[str]:
        """关键词基线检索：按命中次数降序返回 info_id"""
        with self._lock:
            return search_information_ids(self._notes_dir, query, top_k)


class SessionVaultPool:
    """线程安全的会话级存储池：按 session_id 隔离平铺目录，杜绝写入全局知识库"""

    def __init__(
        self,
        runtime_root: Union[str, Path] = "./data/runtime_memory",
        max_cached: int = 128,
        index_cache_max: Optional[int] = None,
    ) -> None:
        self._root = Path(runtime_root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_cached = max(MIN_CACHED_FLOOR, int(max_cached))
        self._index_cache_max = index_cache_max
        self._lock = threading.Lock()
        self._cache: Dict[str, SessionFlatStore] = {}

    @staticmethod
    def sanitize_id(session_id: str) -> str:
        clean = _SAFE_SESSION_RE.sub("_", (session_id or "").strip())
        return clean[:MAX_SESSION_ID_CHARS] if clean else DEFAULT_SESSION_ID

    def get(self, session_id: str) -> SessionFlatStore:
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            if safe_sid in self._cache:
                return self._cache[safe_sid]
            if len(self._cache) >= self._max_cached:
                self._drop_cache_locked(next(iter(self._cache)))
            store = SessionFlatStore(self._root / safe_sid)
            self._cache[safe_sid] = store
            return store

    def update_session_meta(self, session_id: str, **fields: Any) -> None:
        """合并写入会话级元数据小文件：GC 分档与归档指标共用同一载体。"""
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
        """仅从内存缓存移除单个会话 store（调用方须已持锁，绝不触碰磁盘）"""
        return self._cache.pop(safe_sid, None) is not None

    def evict_cache_only(self, session_id: Optional[str] = None) -> bool:
        """仅驱逐内存中的 store 实例，绝不触碰磁盘文件。"""
        if session_id is None:
            return False
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            return self._drop_cache_locked(safe_sid)

    def cached_sessions(self) -> Dict[str, SessionFlatStore]:
        """当前常驻内存的会话 store 快照（供指标与诊断使用）"""
        with self._lock:
            return dict(self._cache)

    def cleanup(self, session_id: str) -> None:
        safe_sid = self.sanitize_id(session_id)
        with self._lock:
            self._cache.pop(safe_sid, None)
        target = self._root / safe_sid
        if target.exists() and target.is_dir():
            shutil.rmtree(target, ignore_errors=True)