# /infra/maintenance/checkpoint_gc.py
"""线程级检查点分层清理（R12）：按 thread 快照数/体积裁剪 + VACUUM 回收磁盘。

设计要点：
1. 判据落在「单 thread」维度：快照数超过 M 或字节数超过上限时，仅保留最近 K 个 superstep；
2. 删除后若库体积仍超阈值，执行一次 VACUUM（先 TRUNCATE WAL）真正回收磁盘；
3. 体积监控：库文件或 WAL 超过告警阈值即打 WARNING，供运维告警抓取；
4. 直连 SQLite 实现，不依赖 LangGraph checkpointer 句柄，可与运行期连接并存。
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_MB = 1024 * 1024


@dataclass(frozen=True)
class CheckpointGcReport:
    """单轮检查点回收结果快照，供启动日志与运维指标使用"""

    threads_scanned: int = 0
    checkpoints_deleted: int = 0
    bytes_before: int = 0
    bytes_after: int = 0
    vacuumed: bool = False
    oversized: bool = False


class CheckpointGc:
    """按 thread 裁剪 SQLite 检查点，并在库超阈值后做一次性 VACUUM"""

    def __init__(
        self,
        sqlite_path: str | Path,
        *,
        max_checkpoints_per_thread: int = 24,
        keep_last_checkpoints: int = 6,
        max_thread_bytes: int = 16 * _MB,
        vacuum_threshold_bytes: int = 200 * _MB,
        warn_threshold_bytes: int = 200 * _MB,
        busy_timeout_seconds: float = 5.0,
    ) -> None:
        self._path = Path(sqlite_path).expanduser()
        self._max_per_thread = max(2, int(max_checkpoints_per_thread))
        self._keep_last = min(max(1, int(keep_last_checkpoints)), self._max_per_thread)
        self._max_thread_bytes = max(1, int(max_thread_bytes))
        self._vacuum_threshold = max(1, int(vacuum_threshold_bytes))
        self._warn_threshold = max(1, int(warn_threshold_bytes))
        self._busy_timeout = max(0.1, float(busy_timeout_seconds))

    def _file_bytes(self, path: Path) -> int:
        try:
            return path.stat().st_size
        except OSError:
            return 0

    def _db_bytes(self) -> int:
        return self._file_bytes(self._path)

    def _wal_bytes(self) -> int:
        return self._file_bytes(Path(str(self._path) + "-wal"))

    def _check_size(self) -> tuple[int, bool]:
        """返回（库体积, 是否超告警阈值）；WAL 单独超阈值同样视为超限"""
        db_bytes = self._db_bytes()
        wal_bytes = self._wal_bytes()
        oversized = db_bytes >= self._warn_threshold or wal_bytes >= self._warn_threshold
        if oversized:
            logger.warning(
                "[CheckpointGc] 检查点体积超告警阈值: db=%.1fMB wal=%.1fMB 阈值=%.1fMB 路径=%s",
                db_bytes / _MB, wal_bytes / _MB, self._warn_threshold / _MB, self._path,
            )
        return db_bytes, oversized

    def _connect(self) -> Optional[sqlite3.Connection]:
        try:
            conn = sqlite3.connect(str(self._path), timeout=self._busy_timeout)
            conn.execute("PRAGMA busy_timeout = %d" % int(self._busy_timeout * 1000))
            return conn
        except sqlite3.Error as exc:
            logger.warning("[CheckpointGc] 打开检查点库失败，跳过本轮回收: %s", exc)
            return None

    def _trim_thread(self, conn: sqlite3.Connection, thread_id: str) -> int:
        """保留该 thread 最近 K 个 superstep，删除其余 checkpoints 与配套 writes"""
        keep_rows = conn.execute(
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ? "
            "ORDER BY checkpoint_id DESC LIMIT ?",
            (thread_id, self._keep_last),
        ).fetchall()
        keep_ids = {row[0] for row in keep_rows}
        if not keep_ids:
            return 0
        stale_ids = [
            row[0]
            for row in conn.execute(
                "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ?", (thread_id,)
            ).fetchall()
            if row[0] not in keep_ids
        ]
        removed = 0
        for checkpoint_id in stale_ids:
            try:
                conn.execute(
                    "DELETE FROM writes WHERE thread_id = ? AND checkpoint_id = ?",
                    (thread_id, checkpoint_id),
                )
                removed += conn.execute(
                    "DELETE FROM checkpoints WHERE thread_id = ? AND checkpoint_id = ?",
                    (thread_id, checkpoint_id),
                ).rowcount or 0
            except sqlite3.Error as exc:
                logger.warning("[CheckpointGc] thread=%s 快照裁剪失败: %s", thread_id, exc)
        if removed:
            logger.info(
                "[CheckpointGc] thread=%s 快照裁剪完成: 删除=%d 保留=%d", thread_id, removed, len(keep_ids)
            )
        return removed

    def _vacuum(self, conn: sqlite3.Connection) -> bool:
        """先 TRUNCATE WAL 再 VACUUM，确保膨胀的 WAL 与空闲页真正归还磁盘"""
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error as exc:
            logger.debug("[CheckpointGc] WAL TRUNCATE 跳过: %s", exc)
        try:
            conn.execute("VACUUM")
            logger.info("[CheckpointGc] VACUUM 完成，已回收空闲页: %s", self._path)
            return True
        except sqlite3.Error as exc:
            logger.warning("[CheckpointGc] VACUUM 失败（库被占用时跳过）: %s", exc)
            return False

    def run(self, thread_id: Optional[str] = None) -> CheckpointGcReport:
        """扫描并按 thread 裁剪检查点；thread_id 非空时仅处理该线程（会话收口钩子）"""
        if not self._path.is_file():
            return CheckpointGcReport()
        bytes_before, oversized = self._check_size()
        conn = self._connect()
        if conn is None:
            return CheckpointGcReport(bytes_before=bytes_before, bytes_after=bytes_before,
                                      oversized=oversized)
        scanned = deleted = 0
        vacuumed = False
        try:
            rows = conn.execute(
                "SELECT thread_id, COUNT(*), "
                "SUM(LENGTH(COALESCE(checkpoint, X'')) + LENGTH(COALESCE(metadata, X''))) "
                "FROM checkpoints GROUP BY thread_id"
            ).fetchall()
            if thread_id is not None:
                rows = [row for row in rows if str(row[0]) == str(thread_id)]
            scanned = len(rows)
            for tid, count, total_bytes in rows:
                if count <= self._max_per_thread and (total_bytes or 0) <= self._max_thread_bytes:
                    continue
                deleted += self._trim_thread(conn, tid)
            if deleted:
                conn.commit()
            if deleted and self._db_bytes() >= self._vacuum_threshold:
                vacuumed = self._vacuum(conn)
        except sqlite3.Error as exc:
            logger.warning("[CheckpointGc] 检查点库扫描失败: %s", exc)
        finally:
            conn.close()

        bytes_after = self._db_bytes()
        report = CheckpointGcReport(
            threads_scanned=scanned,
            checkpoints_deleted=deleted,
            bytes_before=bytes_before,
            bytes_after=bytes_after,
            vacuumed=vacuumed,
            oversized=oversized,
        )
        if scanned or deleted:
            logger.info(
                "[CheckpointGc] 检查点回收完成: 线程=%d 删除=%d 体积=%.1fMB→%.1fMB vacuum=%s",
                report.threads_scanned, report.checkpoints_deleted,
                report.bytes_before / _MB, report.bytes_after / _MB, report.vacuumed,
            )
        return report

    def maybe_collect(self, thread_id: Optional[str] = None) -> None:
        """会话收口轻量入口：仅在库体积超阈值时才做线程裁剪与一次性 VACUUM"""
        if not self._path.is_file():
            return
        if self._db_bytes() < self._vacuum_threshold:
            return
        self.run(thread_id=thread_id)


def build_checkpoint_gc(config: Any) -> Optional[CheckpointGc]:
    """装配入口：非 sqlite 后端返回 None；新旋钮按配置字段自适应取用"""
    if str(getattr(config, "backend", "memory")) != "sqlite":
        return None
    try:
        path = config.resolved_sqlite_path()
    except Exception as exc:
        logger.warning("[CheckpointGc] 解析 sqlite 路径失败，跳过检查点回收: %s", exc)
        return None
    return CheckpointGc(
        path,
        max_checkpoints_per_thread=getattr(config, "max_checkpoints_per_thread", 24),
        keep_last_checkpoints=getattr(config, "keep_last_checkpoints", 6),
        max_thread_bytes=getattr(config, "max_thread_bytes", 16 * _MB),
        vacuum_threshold_bytes=getattr(config, "vacuum_threshold_mb", 200) * _MB,
        warn_threshold_bytes=getattr(config, "warn_size_mb", 200) * _MB,
    )


__all__ = ["CheckpointGc", "CheckpointGcReport", "build_checkpoint_gc"]
