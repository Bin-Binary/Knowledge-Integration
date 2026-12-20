# /components/internal_knowledge/storage/frame_vault_storage.py
"""双层归档存储门面：新建/更新/删除/自愈四类事务共享同一把写锁与同一套 I/O 原语。"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set

from components.internal_knowledge.schemas.frame import (
    DeletePolicy,
    FrameDefinition,
    FrameOutgoingRelation,
    FrameRelationType,
    HealthReport,
)
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.storage import frame_deleter, frame_updater, vault_integrity
from components.internal_knowledge.storage import vault_io
from components.internal_knowledge.storage.framenet_seeder import materialize_native_frame
from components.internal_knowledge.storage.information_archive import (
    information_path,
    load_informations,
    render_information,
    search_information_ids,
)
from components.internal_knowledge.storage.vault_query import VaultQueryLayer


class FrameVaultStorage(VaultQueryLayer):
    """双层归档存储：<vault_root>/information/ 与 <vault_root>/frames/ + Q2/Q3/Q4 查询"""

    def __init__(self, vault_root: Path | str) -> None:
        self._root = Path(vault_root)
        self._layout = vault_io.VaultLayout(
            root=self._root,
            frames_dir=self._root / vault_io.FRAMES_DIR_NAME,
            information_dir=self._root / vault_io.INFORMATION_DIR_NAME,
            index_path=self._root / vault_io.FRAME_INDEX_FILENAME,
        )
        self._lock = threading.RLock()
        self._layout.information_dir.mkdir(parents=True, exist_ok=True)
        self._layout.frames_dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            vault_io.ensure_index(self._layout.index_path, self._layout.frames_dir)
        VaultQueryLayer.__init__(self, self._layout)

    def save_informations(self, infos: Sequence[Information]) -> List[str]:
        """幂等写入 information/<info_id>.md，返回落盘路径列表"""
        paths: List[str] = []
        with self._lock:
            for info in infos:
                path = information_path(self._layout.information_dir, info.info_id)
                vault_io.write_atomic(path, render_information(info))
                paths.append(str(path))
        return paths

    def load_informations(self, info_ids: Sequence[str]) -> List[Information]:
        """按主键批量水合离散原文切片（只读，缺失项静默跳过）"""
        with self._lock:
            return load_informations(self._layout.information_dir, info_ids)

    def search_informations(self, query: str, top_k: int) -> List[str]:
        """原文切片关键词基线检索：返回命中的 info_id 列表"""
        with self._lock:
            return search_information_ids(self._layout.information_dir, query, top_k)

    def create_frame(self, frame: FrameDefinition, cascade_seed: bool = True) -> FrameDefinition:
        """新建框架：禁止覆盖已存在框架，父框架缺失时按需级联懒加载物化"""
        with self._lock:
            if vault_io.frame_path(self._layout.frames_dir, frame.frame_name).exists():
                raise FileExistsError(
                    f"框架 '{frame.frame_name}' 已存在，更新阶段走 enrich_frame 路径"
                )
            self._ensure_parent_frames(frame, cascade_seed, seen=set())
            self._validate_inheritance_completeness(frame)
            vault_io.write_frame(self._layout.frames_dir, frame)
            vault_io.refresh_index(self._layout.index_path, self._layout.frames_dir)
            self.refresh()
        return frame

    def enrich_frame(
        self,
        frame_name: str,
        *,
        new_lex_units: Sequence[str] = (),
        new_relations: Sequence[FrameOutgoingRelation] = (),
        new_info_ids: Sequence[str] = (),
        cascade_seed: bool = True,
    ) -> FrameDefinition:
        """U1 原地增量丰富（写锁内委托 frame_updater）"""
        with self._lock:
            frame = frame_updater.enrich_frame(
                self._layout,
                frame_name,
                new_lex_units=new_lex_units,
                new_relations=new_relations,
                new_info_ids=new_info_ids,
                cascade_seed=cascade_seed,
            )
            self.refresh()
        return frame

    def split_migrate_frame(
        self,
        parent_frame_name: str,
        *,
        child_frames: Sequence[FrameDefinition],
        migrated_info_ids: Sequence[str],
        migrated_lex_units: Sequence[str],
    ) -> None:
        """U2 裂变剥离与迁移（写锁内委托 frame_updater）"""
        with self._lock:
            frame_updater.split_migrate_frame(
                self._layout,
                parent_frame_name,
                child_frames=child_frames,
                migrated_info_ids=migrated_info_ids,
                migrated_lex_units=migrated_lex_units,
            )
            self.refresh()

    def delete_frame(
        self,
        frame_name: str,
        *,
        policy: DeletePolicy = DeletePolicy.RESTRICT,
        force_seed: bool = False,
        hard_delete: bool = False,
    ) -> List[str]:
        """删除阶段 5 步原子事务（写锁内委托 frame_deleter）"""
        with self._lock:
            removed = frame_deleter.delete_frame(
                self._layout,
                frame_name,
                policy=policy,
                force_seed=force_seed,
                hard_delete=hard_delete,
            )
            self.refresh()
        return removed

    def delete_informations(
        self, info_ids: Sequence[str], *, hard_delete: bool = False
    ) -> List[str]:
        """原文切片删除入口：级联淘汰失效引用并回收孤儿框架"""
        with self._lock:
            removed = frame_deleter.delete_informations(
                self._layout, info_ids, hard_delete=hard_delete
            )
            self.refresh()
        return removed

    def update_frame_status(self, frame_name: str, status: str) -> FrameDefinition:
        """U5 准入状态迁移（写锁内委托 frame_updater，并刷新注册表快照）"""
        with self._lock:
            frame = frame_updater.update_status(self._layout, frame_name, status)
            self.refresh()
        return frame

    def verify_integrity(self, auto_heal_seeds: bool = True) -> HealthReport:
        """运行期安全保险丝：自愈补全种子、上报断链、重建注册表"""
        with self._lock:
            return vault_integrity.verify_integrity(self._layout, auto_heal_seeds=auto_heal_seeds)

    def get_frame_catalog(self) -> str:
        """返回轻量文本目录，供抽取阶段做防重对齐（不返回完整框架定义）"""
        with self._lock:
            payload = vault_io.ensure_index(self._layout.index_path, self._layout.frames_dir)
        entries: Dict[str, Dict[str, Any]] = payload.get("frames", {})
        lines = [f"# frame_index {vault_io.INDEX_SCHEMA_VERSION} total={len(entries)}"]
        for frame_name, entry in entries.items():
            core = ",".join(entry.get("core_fes", []))
            lines.append(
                f"- {frame_name} (lu={entry.get('lu_count', 0)}, core={core}, "
                f"source={entry.get('source')}): {entry.get('summary', '')}"
            )
        return "\n".join(lines)

    def _inheritance_parents(self, frame: FrameDefinition) -> List[str]:
        return [
            r.target_frame for r in frame.relations
            if r.relation_type is FrameRelationType.INHERITANCE
        ]

    def _ensure_parent_frames(
        self, frame: FrameDefinition, cascade_seed: bool, seen: Set[str]
    ) -> None:
        """父框架继承完备性校验前置：本地缺失时递归从 framenet_v17 懒加载物化"""
        for parent_name in self._inheritance_parents(frame):
            if parent_name in seen:
                continue
            seen.add(parent_name)
            parent = vault_io.load_frame(self._layout.frames_dir, parent_name)
            if parent is not None:
                self._ensure_parent_frames(parent, cascade_seed, seen)
                continue
            if not cascade_seed:
                raise ValueError(
                    f"父框架 '{parent_name}' 不在本地库中，且 cascade_seed=False 禁止懒加载物化"
                )
            parent = materialize_native_frame(parent_name)
            if parent is None:
                raise ValueError(
                    f"父框架 '{parent_name}' 无法从 framenet_v17 物化（语料缺失或名称无效）"
                )
            vault_io.write_frame(self._layout.frames_dir, parent)
            self._ensure_parent_frames(parent, cascade_seed, seen)

    def _validate_inheritance_completeness(self, frame: FrameDefinition) -> None:
        """《FrameNet II》Sec 6.1.1：子框架槽位数不得少于父框架 Core FE 数量"""
        for parent_name in self._inheritance_parents(frame):
            parent = vault_io.load_frame(self._layout.frames_dir, parent_name)
            if parent is None:
                continue
            if len(frame.frame_elements) < len(parent.core_elements):
                raise ValueError(
                    f"框架 '{frame.frame_name}' 仅有 {len(frame.frame_elements)} 个 FE，"
                    f"少于父框架 '{parent_name}' 的 {len(parent.core_elements)} 个 Core FE，"
                    "违反继承完备性约束"
                )