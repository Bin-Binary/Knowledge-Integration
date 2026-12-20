# /components/internal_knowledge/storage/vault_integrity.py
"""运行期安全保险丝：全量扫描 + 原生种子自愈补全 + 断链/缺失引用上报 + 索引重建。"""
from __future__ import annotations

import json
from collections import deque
from typing import Deque, List, Set, Tuple

from components.internal_knowledge.schemas.frame import (
    SEED_SOURCE_ID,
    FrameDefinition,
    HealthReport,
)
from components.internal_knowledge.storage import vault_io
from components.internal_knowledge.storage.framenet_seeder import materialize_native_frame
from components.internal_knowledge.storage.information_archive import (
    INFORMATION_FILE_SUFFIX,
    information_path,
)


def _heal_relations(
    layout: vault_io.VaultLayout, frames: List[FrameDefinition], auto_heal_seeds: bool
) -> Tuple[List[str], List[str]]:
    """出边目标缺失时懒加载物化补全（含新补全框架的递归出边）；仍缺失则登记断链"""
    queue: Deque[FrameDefinition] = deque(frames)
    known: Set[str] = {frame.frame_name for frame in frames}
    healed: List[str] = []
    dangling: List[str] = []
    while queue:
        frame = queue.popleft()
        for relation in frame.relations:
            target = relation.target_frame
            if target in known:
                continue
            seed = materialize_native_frame(target) if auto_heal_seeds else None
            if seed is None:
                dangling.append(f"{frame.frame_name} -> {target}")
                continue
            vault_io.write_frame(layout.frames_dir, seed)
            known.add(target)
            healed.append(target)
            queue.append(seed)
    return healed, dangling


def _missing_info_refs(
    layout: vault_io.VaultLayout, frames: List[FrameDefinition]
) -> List[str]:
    """检查 source_info_ids（跳过原生种子标记）在 information/ 下是否存在实体文件"""
    missing: List[str] = []
    for frame in frames:
        for info_id in frame.source_info_ids:
            if info_id == SEED_SOURCE_ID:
                continue
            if not information_path(layout.information_dir, info_id).exists():
                missing.append(info_id)
    return missing


def _index_matches(layout: vault_io.VaultLayout, frames: List[FrameDefinition]) -> bool:
    """对比磁盘注册表与实时扫描派生结果，任何偏差即判定需要自愈重建"""
    expected = vault_io.build_index_payload(frames)
    try:
        actual = json.loads(layout.index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return actual == expected


def verify_integrity(
    layout: vault_io.VaultLayout, auto_heal_seeds: bool = True
) -> HealthReport:
    """全量扫描 frames/ 与 information/：自愈补全种子、登记断链、重建注册表"""
    frames = vault_io.iter_frames(layout.frames_dir)
    healed, dangling = _heal_relations(layout, frames, auto_heal_seeds)
    if healed:
        frames = vault_io.iter_frames(layout.frames_dir)
    missing = _missing_info_refs(layout, frames)
    rebuilt = not _index_matches(layout, frames)
    if rebuilt:
        vault_io.refresh_index(layout.index_path, layout.frames_dir)
    total_informations = len(list(layout.information_dir.glob(f"*{INFORMATION_FILE_SUFFIX}")))
    return HealthReport(
        is_healthy=not dangling and not missing,
        total_frames=len(frames),
        total_informations=total_informations,
        healed_seeds=healed,
        dangling_relations=dangling,
        missing_info_refs=missing,
        index_rebuilt=rebuilt,
    )