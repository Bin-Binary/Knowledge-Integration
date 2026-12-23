# /components/internal_knowledge/storage/vault_integrity.py
"""运行期安全保险丝：全量扫描 + 原生种子自愈补全 + 断链/缺失引用上报 + 索引重建。"""
from __future__ import annotations

import json
import logging
from collections import deque
from typing import Deque, Dict, List, Set, Tuple

from components.internal_knowledge.schemas.frame import (
    SEED_SOURCE_ID,
    FrameDefinition,
    FrameOutgoingRelation,
    HealthReport,
)
from components.internal_knowledge.storage import vault_io
from components.internal_knowledge.storage.framenet_seeder import materialize_native_frame
from components.internal_knowledge.storage.information_archive import (
    INFORMATION_FILE_SUFFIX,
    information_path,
)

logger = logging.getLogger(__name__)


def _heal_relations(
    layout: vault_io.VaultLayout, frames: List[FrameDefinition], auto_heal_seeds: bool
) -> Tuple[List[str], List[str]]:
    """出边目标缺失时自动大小写纠偏或懒加载物化补全；仍缺失则登记断链（绝不抛异常中断校验）"""
    queue: Deque[FrameDefinition] = deque(frames)
    known: Set[str] = {frame.frame_name for frame in frames}
    known_lower: Dict[str, str] = {frame.frame_name.casefold(): frame.frame_name for frame in frames}
    healed: List[str] = []
    dangling: List[str] = []

    while queue:
        frame = queue.popleft()
        updated_relations: List[FrameOutgoingRelation] = []
        seen_edges: Set[Tuple[str, str]] = set()
        dirty = False

        for relation in frame.relations:
            target = relation.target_frame
            if target not in known:
                # 1. 大小写归一化自愈（如 Link_error -> Link_Error）
                canonical = known_lower.get(target.casefold())
                if canonical is not None:
                    target = canonical
                    relation = relation.model_copy(update={"target_frame": canonical})
                    dirty = True
                elif auto_heal_seeds:
                    # 2. 安全懒加载原生种子，捕获底层 FramenetError 防止未知领域词炸穿校验
                    try:
                        seed = materialize_native_frame(target)
                    except Exception as exc:
                        logger.debug("[VaultIntegrity] 原生种子检索跳过 '%s': %s", target, exc)
                        seed = None

                    if seed is not None:
                        vault_io.write_frame(layout.frames_dir, seed)
                        known.add(seed.frame_name)
                        known_lower[seed.frame_name.casefold()] = seed.frame_name
                        healed.append(seed.frame_name)
                        queue.append(seed)
                    else:
                        dangling.append(f"{frame.frame_name} -> {target}")
                else:
                    dangling.append(f"{frame.frame_name} -> {target}")

            edge_key = (relation.relation_type.value, target)
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                updated_relations.append(relation)
            else:
                # 大小写纠偏后若与已有出边重复（如 Link_error 与 Link_Error 合并），自动去重
                dirty = True

        if dirty:
            healed_frame = frame.model_copy(update={"relations": updated_relations})
            vault_io.write_frame(layout.frames_dir, healed_frame)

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
