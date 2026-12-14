# /components/internal_knowledge/memory/user_store.py
"""L3 用户级记忆存储（D10）：复合身份键 + 事件溯源 + 每日折叠快照。

设计要点：
1. 主键为 `(tenant_id, user_id)` 复合身份键：`user_id` 必须由调用方显式传入，绝不从 `session_id` 推导，
   否则同一用户跨会话记忆无法归并、不同用户可能被错误合并。
2. 目录名取 `sha256(f"{tenant_id}:{user_id}:{salt}")[:16]`：明文身份只进受控的 `_index.json`，不落路径，
   索引哈希化后可对外暴露而不泄露 PII。
3. 事件流按 `events/YYYY-MM.jsonl` 追加写，`event_id` 由事实内容确定性哈希派生，
   重复提交天然幂等（不依赖上游是否去重）。
4. `profile.json` 是折叠出的"当前有效画像"快照：同一 `fact_key` 以最新事件覆盖，
   消费侧只读快照，无需扫全量事件。
5. 超过保留期的事件按月归档至 `archive/`，不再参与折叠，既控体量又留审计痕迹。
6. 每份落盘数据带 `schema_version`，加载时就地补齐默认值，老数据无需停机改格式。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "v1"
INDEX_FILENAME = "_index.json"
PROFILE_FILENAME = "profile.json"
EVENTS_DIRNAME = "events"
ARCHIVE_DIRNAME = "archive"
_TENANT_SAFE_PATTERN = re.compile(r"[^a-zA-Z0-9_-]")
_STORE_CACHE: Dict[Tuple[str, str], "UserMemoryStore"] = {}
_STORE_CACHE_LOCK = threading.Lock()


@dataclass(frozen=True)
class UserFoldReport:
    """折叠批次结果（供调度器与健康检查读取，字段缺失即视为 0）"""

    users_scanned: int = 0
    users_folded: int = 0
    events_archived: int = 0
    users_skipped: int = 0

    def merge(self, other: "UserFoldReport") -> "UserFoldReport":
        return UserFoldReport(
            users_scanned=self.users_scanned + other.users_scanned,
            users_folded=self.users_folded + other.users_folded,
            events_archived=self.events_archived + other.events_archived,
            users_skipped=self.users_skipped + other.users_skipped,
        )


class UserMemoryStore:
    """L3 用户级记忆存储：事件溯源追加 + 每日折叠 + 保留期归档（单进程内线程安全）"""

    def __init__(
        self,
        root: str | Path,
        salt: str,
        *,
        retention_days: int = 180,
        now_fn: Optional[Callable[[], float]] = None,
    ) -> None:
        if not str(root).strip():
            raise ValueError("UserMemoryStore.root 不能为空")
        if not str(salt).strip():
            raise ValueError("UserMemoryStore.salt 不能为空：空盐会导致跨部署哈希碰撞")
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._salt = str(salt)
        self._retention_days = max(1, int(retention_days))
        self._now: Callable[[], float] = now_fn or time.time
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # 1. 身份键与路径解析
    # ------------------------------------------------------------------
    @property
    def root(self) -> Path:
        return self._root

    def user_key(self, tenant_id: str, user_id: str) -> str:
        """复合身份键的索引哈希：`(tenant_id, user_id)` + 盐 -> 稳定 16 位短哈希"""
        seed = f"{self._require(tenant_id, 'tenant_id')}:{self._require(user_id, 'user_id')}:{self._salt}"
        return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]

    def tenant_dir(self, tenant_id: str) -> Path:
        return self._root / self._safe_segment(self._require(tenant_id, "tenant_id"))

    def user_dir(self, tenant_id: str, user_id: str) -> Path:
        return self.tenant_dir(tenant_id) / self.user_key(tenant_id, user_id)

    @staticmethod
    def _require(value: Optional[str], field: str) -> str:
        clean = (value or "").strip()
        if not clean:
            raise ValueError(
                f"{field} 不可为空：L3 复合身份键必须由调用方显式传入，禁止从 session_id 推导"
            )
        return clean

    @staticmethod
    def _safe_segment(segment: str) -> str:
        safe = _TENANT_SAFE_PATTERN.sub("_", segment)
        if not safe:
            raise ValueError(f"身份段 '{segment}' 不含任何可落盘字符，拒绝创建目录")
        return safe

    # ------------------------------------------------------------------
    # 2. 事件写入（幂等追加）
    # ------------------------------------------------------------------
    def event_id_for(
        self, tenant_id: str, user_id: str, fact_key: Optional[str], fact: str
    ) -> str:
        """内容确定性派生的事件 ID：同一用户同一内容重复提交必然同 ID"""
        payload = json.dumps(
            {
                "tenant_id": tenant_id.strip(),
                "user_id": user_id.strip(),
                "fact_key": (fact_key or "").strip() or None,
                "fact": fact.strip(),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return "evt_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]

    def append_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        fact: str,
        fact_key: Optional[str] = None,
        event_id: Optional[str] = None,
        source_session: Optional[str] = None,
        source_trace: Optional[str] = None,
    ) -> Tuple[str, bool]:
        """追加一条用户级事实事件，返回 `(event_id, 是否真实写入)`"""
        tenant = self._require(tenant_id, "tenant_id")
        user = self._require(user_id, "user_id")
        clean_fact = (fact or "").strip()
        if not clean_fact:
            raise ValueError("fact 不能为空")
        clean_key = (fact_key or "").strip() or None
        eid = (event_id or "").strip() or self.event_id_for(tenant, user, clean_key, clean_fact)

        with self._lock:
            if self._has_event(tenant, user, eid):
                return eid, False
            ts = float(self._now())
            record: Dict[str, Any] = {
                "event_id": eid,
                "schema_version": SCHEMA_VERSION,
                "tenant_id": tenant,
                "user_key": self.user_key(tenant, user),
                "fact_key": clean_key,
                "fact": clean_fact,
                "source_session": source_session,
                "source_trace": source_trace,
                "ts": ts,
            }
            events_dir = self.user_dir(tenant, user) / EVENTS_DIRNAME
            events_dir.mkdir(parents=True, exist_ok=True)
            month = time.strftime("%Y-%m", time.localtime(ts))
            target = events_dir / f"{month}.jsonl"
            with target.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            self._touch_index(tenant, user, ts)
            return eid, True

    def _has_event(self, tenant_id: str, user_id: str, event_id: str) -> bool:
        for record in self.load_events(tenant_id, user_id, include_archived=False):
            if record.get("event_id") == event_id:
                return True
        return False

    # ------------------------------------------------------------------
    # 3. 事件读取与画像折叠
    # ------------------------------------------------------------------
    def load_events(
        self, tenant_id: str, user_id: str, *, include_archived: bool = False
    ) -> List[Dict[str, Any]]:
        """按时间升序返回事件流（默认只含未归档事件）"""
        base = self.user_dir(tenant_id, user_id)
        dirs = [base / EVENTS_DIRNAME]
        if include_archived:
            dirs.append(base / ARCHIVE_DIRNAME)
        records: List[Dict[str, Any]] = []
        for directory in dirs:
            if not directory.is_dir():
                continue
            for path in sorted(directory.glob("*.jsonl")):
                records.extend(self._iter_jsonl(path))
        records.sort(key=lambda item: float(item.get("ts") or 0.0))
        return records

    def _iter_jsonl(self, path: Path) -> Iterator[Dict[str, Any]]:
        try:
            with path.open("r", encoding="utf-8") as fp:
                for line in fp:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        logger.warning("[L3Memory] 跳过损坏事件行: %s", path.name)
                        continue
                    if isinstance(record, dict):
                        record.setdefault("schema_version", SCHEMA_VERSION)
                        yield record
        except OSError as exc:
            logger.warning("[L3Memory] 事件文件不可读 %s: %s", path, exc)

    def load_profile(self, tenant_id: str, user_id: str) -> Dict[str, Any]:
        """读取最近一次折叠快照；不存在时返回空画像（调用方无需判空分支）"""
        path = self.user_dir(tenant_id, user_id) / PROFILE_FILENAME
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("[L3Memory] 画像快照不可读 %s: %s", path, exc)
            return {}
        if not isinstance(payload, dict):
            return {}
        payload.setdefault("schema_version", SCHEMA_VERSION)
        return payload

    def profile_view(self, tenant_id: str, user_id: str) -> Dict[str, str]:
        """消费侧只读视图 `{fact_key: fact}`：优先读快照，快照缺失时按事件即时折叠一次"""
        snapshot = self.load_profile(tenant_id, user_id)
        if not snapshot and self.load_events(tenant_id, user_id):
            snapshot = self.fold(tenant_id, user_id)
        facts = snapshot.get("facts") if isinstance(snapshot, dict) else None
        if not isinstance(facts, dict):
            return {}
        return {
            str(key): (item.get("fact") if isinstance(item, dict) else item)
            for key, item in facts.items()
        }

    def fold(self, tenant_id: str, user_id: str) -> Dict[str, Any]:
        """将事件流折叠为当前有效画像快照，并顺带归档超期事件"""
        tenant = self._require(tenant_id, "tenant_id")
        user = self._require(user_id, "user_id")
        with self._lock:
            archived = self._archive_expired(tenant, user)
            events = self.load_events(tenant, user)
            facts: Dict[str, Dict[str, Any]] = {}
            for record in events:
                key = str(record.get("fact_key") or record.get("event_id") or "")
                if not key:
                    continue
                facts[key] = {
                    "fact": record.get("fact"),
                    "event_id": record.get("event_id"),
                    "ts": record.get("ts"),
                }
            profile: Dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "tenant_id": tenant,
                "user_key": self.user_key(tenant, user),
                "updated_at": float(self._now()),
                "event_count": len(events),
                "fact_count": len(facts),
                "archived_events": archived,
                "facts": facts,
            }
            self._write_json(self.user_dir(tenant, user) / PROFILE_FILENAME, profile)
            logger.info(
                "[L3Memory] 折叠完成 tenant=%s user_key=%s facts=%d events=%d archived=%d",
                tenant,
                profile["user_key"],
                len(facts),
                len(events),
                archived,
            )
            return profile

    def _archive_expired(self, tenant_id: str, user_id: str) -> int:
        """把整月早于保留期的事件文件移入 archive/，返回归档的事件条数"""
        base = self.user_dir(tenant_id, user_id)
        events_dir = base / EVENTS_DIRNAME
        if not events_dir.is_dir():
            return 0
        cutoff = float(self._now()) - self._retention_days * 86400.0
        archived = 0
        for path in sorted(events_dir.glob("*.jsonl")):
            month = path.stem
            try:
                month_start = time.mktime(time.strptime(f"{month}-01", "%Y-%m-%d"))
            except ValueError:
                continue
            if month_start >= cutoff:
                continue
            archive_dir = base / ARCHIVE_DIRNAME
            archive_dir.mkdir(parents=True, exist_ok=True)
            target = archive_dir / path.name
            try:
                text = path.read_text(encoding="utf-8")
                count = sum(1 for line in text.splitlines() if line.strip())
                with target.open("a", encoding="utf-8") as fp:
                    fp.write(text)
                path.unlink()
                archived += count
            except OSError as exc:
                logger.warning("[L3Memory] 事件归档失败 %s: %s", path, exc)
        return archived

    # ------------------------------------------------------------------
    # 4. 索引与批量折叠（供定时任务调用）
    # ------------------------------------------------------------------
    def list_users(self, tenant_id: str) -> Dict[str, Dict[str, Any]]:
        """返回租户下 `user_key -> 索引条目`（明文身份仅在此处受控暴露）"""
        return dict(self._read_index(tenant_id).get("users", {}))

    def _read_index(self, tenant_id: str) -> Dict[str, Any]:
        path = self.tenant_dir(tenant_id) / INDEX_FILENAME
        if not path.is_file():
            return {"schema_version": SCHEMA_VERSION, "tenant_id": tenant_id, "users": {}}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("[L3Memory] 索引不可读 %s: %s", path, exc)
            return {"schema_version": SCHEMA_VERSION, "tenant_id": tenant_id, "users": {}}
        if not isinstance(payload, dict):
            payload = {}
        payload.setdefault("schema_version", SCHEMA_VERSION)
        payload.setdefault("tenant_id", tenant_id)
        if not isinstance(payload.get("users"), dict):
            payload["users"] = {}
        return payload

    def _touch_index(self, tenant_id: str, user_id: str, ts: float) -> None:
        payload = self._read_index(tenant_id)
        key = self.user_key(tenant_id, user_id)
        entry = payload["users"].get(key)
        if not isinstance(entry, dict):
            entry = {"first_seen": ts}
        entry["tenant_id"] = tenant_id
        entry["user_id"] = user_id
        entry["last_seen"] = ts
        entry.setdefault("first_seen", ts)
        payload["users"][key] = entry
        payload["updated_at"] = ts
        self._write_json(self.tenant_dir(tenant_id) / INDEX_FILENAME, payload)

    def fold_all(self) -> UserFoldReport:
        """遍历全部租户与用户执行折叠（定时任务入口，异常按用户隔离不中断整批）"""
        report = UserFoldReport()
        if not self._root.is_dir():
            return report
        for tenant_dir in sorted(self._root.iterdir()):
            if not tenant_dir.is_dir() or tenant_dir.name.startswith("_"):
                continue
            tenant_id = tenant_dir.name
            index = self._read_index(tenant_id)
            for user_key, entry in sorted(index.get("users", {}).items()):
                report = report.merge(UserFoldReport(users_scanned=1))
                user_id = str((entry or {}).get("user_id") or "").strip()
                if not user_id:
                    report = report.merge(UserFoldReport(users_skipped=1))
                    logger.warning("[L3Memory] 索引条目缺少 user_id，跳过 user_key=%s", user_key)
                    continue
                try:
                    profile = self.fold(tenant_id, user_id)
                except Exception as exc:
                    report = report.merge(UserFoldReport(users_skipped=1))
                    logger.warning(
                        "[L3Memory] 用户折叠失败 tenant=%s user_key=%s: %s", tenant_id, user_key, exc
                    )
                    continue
                report = report.merge(
                    UserFoldReport(
                        users_folded=1,
                        events_archived=int(profile.get("archived_events") or 0),
                    )
                )
        if report.users_scanned:
            logger.info(
                "[L3Memory] 批量折叠完成 scanned=%d folded=%d archived=%d skipped=%d",
                report.users_scanned,
                report.users_folded,
                report.events_archived,
                report.users_skipped,
            )
        return report

    def run(self) -> UserFoldReport:
        """维护任务入口（对齐 MaintenanceTask 契约，供定时调度器统一调用）"""
        return self.fold_all()

    # ------------------------------------------------------------------
    # 5. 原子落盘
    # ------------------------------------------------------------------
    @staticmethod
    def _write_json(path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        os.replace(tmp, path)


def get_user_memory_store(
    root: str | Path,
    salt: str,
    *,
    retention_days: int = 180,
    now_fn: Optional[Callable[[], float]] = None,
) -> UserMemoryStore:
    """进程内共享同一实例：装配层与生命周期层按 `(root, salt)` 拿到同一对象，锁与索引天然一致"""
    resolved = str(Path(root).resolve())
    cache_key = (resolved, str(salt))
    with _STORE_CACHE_LOCK:
        store = _STORE_CACHE.get(cache_key)
        if store is None:
            store = UserMemoryStore(
                root=resolved,
                salt=salt,
                retention_days=retention_days,
                now_fn=now_fn,
            )
            _STORE_CACHE[cache_key] = store
        return store
