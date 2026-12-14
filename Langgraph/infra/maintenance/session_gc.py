# /infra/maintenance/session_gc.py
"""会话级磁盘 TTL 回收（D4）：按 risk_profile 分档过期，指标先落库后删除。

设计要点：
1. 目录是回收单元，TTL 由会话侧声明的 risk_profile 决定，未声明时落默认档；
2. dag 检查点卡片（topic 前缀可识别）单独按 `dag_checkpoint_step` 档过期，不必等整会话；
3. 归档指标通过 `SessionArchiveRecorder` 抽象注入（依赖倒置），本层不认识任何统计库实现；
4. 归档失败即跳过删除，绝不出现"先删后记"导致指标永久丢失。
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Protocol, runtime_checkable

import yaml

from infra.param_binding import bind_kwargs

logger = logging.getLogger(__name__)

SESSION_META_FILENAME = "_session_meta.json"
DAG_TTL_KEY = "dag_checkpoint_step"
DAG_TOPIC_PREFIX = "dag_checkpoint:step_"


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


@dataclass(frozen=True)
class GcReport:
    """单轮 GC 结果快照，供启动日志与运维指标使用"""

    sessions_scanned: int = 0
    sessions_deleted: int = 0
    sessions_skipped: int = 0
    checkpoints_deleted: int = 0
    bytes_freed: int = 0


def _read_frontmatter(card: Path) -> Dict[str, Any]:
    """只解析首部 YAML Frontmatter，正文不载入内存"""
    try:
        with card.open("r", encoding="utf-8", errors="ignore") as fp:
            head = fp.readline()
            if head.strip() != "---":
                return {}
            lines: List[str] = []
            for line in fp:
                if line.strip() == "---":
                    break
                lines.append(line)
            return yaml.safe_load("".join(lines)) or {}
    except (OSError, yaml.YAMLError):
        return {}


def _load_meta(session_dir: Path) -> Dict[str, Any]:
    meta_file = session_dir / SESSION_META_FILENAME
    if not meta_file.is_file():
        return {}
    try:
        return json.loads(meta_file.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        return {}


class SessionGc:
    """按 TTL 回收 runtime_memory 下的会话目录"""

    def __init__(
        self,
        runtime_root: str | Path,
        ttl_by_risk_profile: Mapping[str, int],
        *,
        recorder: Optional[SessionArchiveRecorder] = None,
        default_risk_profile: str = "PARAMETRIC_DYNAMIC",
        dag_ttl_key: str = DAG_TTL_KEY,
        dag_topic_prefix: str = DAG_TOPIC_PREFIX,
        now_fn=time.time,
    ) -> None:
        self._root = Path(runtime_root)
        self._ttl = {str(k): int(v) for k, v in ttl_by_risk_profile.items()}
        self._recorder = recorder
        self._default_profile = default_risk_profile
        self._dag_ttl_key = dag_ttl_key
        self._dag_topic_prefix = dag_topic_prefix
        self._now = now_fn

    def _resolve_ttl(self, profile: str) -> Optional[int]:
        if profile in self._ttl:
            return self._ttl[profile]
        return self._ttl.get(self._default_profile)

    def _iter_session_dirs(self) -> List[Path]:
        if not self._root.is_dir():
            return []
        return [p for p in self._root.iterdir() if p.is_dir()]

    def _is_dag_checkpoint(self, card: Path) -> bool:
        topic = str(_read_frontmatter(card).get("topic") or "")
        return topic.startswith(self._dag_topic_prefix)

    def _expire_checkpoints(self, session_dir: Path, now: float) -> tuple[int, int]:
        dag_ttl = self._ttl.get(self._dag_ttl_key)
        if dag_ttl is None:
            return 0, 0
        removed = 0
        freed = 0
        for card in session_dir.rglob("*.md"):
            try:
                stat = card.stat()
            except OSError:
                continue
            if now - stat.st_mtime <= dag_ttl or not self._is_dag_checkpoint(card):
                continue
            try:
                card.unlink()
            except OSError:
                continue
            removed += 1
            freed += stat.st_size
        return removed, freed

    def _archive(self, summary: Mapping[str, Any]) -> bool:
        if self._recorder is None:
            return True
        try:
            self._recorder.record(summary)
            return True
        except Exception as exc:
            logger.warning("会话归档指标写入失败，跳过删除: %s", exc)
            return False

    def run(self) -> GcReport:
        scanned = deleted = skipped = checkpoints = freed_total = 0
        now = self._now()

        for session_dir in self._iter_session_dirs():
            scanned += 1
            cp_removed, cp_freed = self._expire_checkpoints(session_dir, now)

            cards = [p for p in session_dir.rglob("*.md")]
            last_activity = max((p.stat().st_mtime for p in cards if p.exists()), default=0.0)
            if not last_activity:
                try:
                    last_activity = session_dir.stat().st_mtime
                except OSError:
                    continue

            meta = _load_meta(session_dir)
            profile = str(meta.get("risk_profile") or self._default_profile)
            ttl = self._resolve_ttl(profile)
            if ttl is None or now - last_activity <= ttl:
                checkpoints += cp_removed
                freed_total += cp_freed
                continue

            size_bytes = sum(p.stat().st_size for p in cards if p.exists())
            summary: Dict[str, Any] = dict(meta)
            summary.update(
                {
                    "session_id": session_dir.name,
                    "risk_profile": profile,
                    "ttl_seconds": ttl,
                    "last_activity": last_activity,
                    "session_age_seconds": int(now - last_activity),
                    "cards_remaining": len(cards),
                    "expired_checkpoints": cp_removed,
                    "size_bytes": size_bytes,
                }
            )
            if not self._archive(summary):
                skipped += 1
                checkpoints += cp_removed
                freed_total += cp_freed
                continue

            try:
                shutil.rmtree(session_dir)
            except OSError as exc:
                logger.warning("会话目录删除失败，跳过: %s", exc)
                skipped += 1
                checkpoints += cp_removed
                freed_total += cp_freed
                continue

            deleted += 1
            checkpoints += cp_removed
            freed_total += cp_freed + size_bytes

        report = GcReport(
            sessions_scanned=scanned,
            sessions_deleted=deleted,
            sessions_skipped=skipped,
            checkpoints_deleted=checkpoints,
            bytes_freed=freed_total,
        )
        if scanned:
            logger.info(
                "会话 GC 完成: 扫描=%d 删除=%d 跳过=%d 检查点清理=%d 释放=%.1fKB",
                report.sessions_scanned,
                report.sessions_deleted,
                report.sessions_skipped,
                report.checkpoints_deleted,
                report.bytes_freed / 1024.0,
            )
        return report


def build_session_gc(
    config: Any,
    runtime_root: str | Path,
    *,
    recorder: Optional[SessionArchiveRecorder] = None,
) -> SessionGc:
    """装配入口：候选参数按 SessionGc 签名自适应裁剪，新增旋钮无需改动调用方"""
    candidates = {
        "runtime_root": runtime_root,
        "ttl_by_risk_profile": config.ttl_by_risk_profile,
        "default_risk_profile": getattr(config, "default_risk_profile", "PARAMETRIC_DYNAMIC"),
        "recorder": recorder,
    }
    return SessionGc(**bind_kwargs(SessionGc, candidates))
