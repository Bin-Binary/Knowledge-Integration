# /components/internal_knowledge/storage/frame_updater.py
"""更新阶段算子：U1 原地增量丰富 / U2 裂变剥离迁移 / U4 源变更级联淘汰。"""
from __future__ import annotations

import logging
from typing import List, Literal, Optional, Sequence, Set

from components.internal_knowledge.schemas.frame import (
    MIN_LEX_UNITS_FOR_LEXICAL,
    DeletePolicy,
    FrameDefinition,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.storage import vault_io
from components.internal_knowledge.storage.framenet_seeder import materialize_native_frame
from components.internal_knowledge.storage.frame_topology import (
    merge_relations,
    validate_no_hierarchy_cycle,
)

LOGGER = logging.getLogger(__name__)

OVERLOAD_INFO_THRESHOLD = 15
CHILD_LINK_RELATIONS: Set[FrameRelationType] = {
    FrameRelationType.INHERITANCE,
    FrameRelationType.SUBFRAME,
}


def _rebuild(frame: FrameDefinition, **overrides: object) -> FrameDefinition:
    """以原定义为基座覆盖指定字段重建（保证 Core FE/definition 等契约字段不变）"""
    payload = frame.model_dump(mode="python")
    payload.update(overrides)
    return FrameDefinition.model_validate(payload)


def _ensure_target_frames(
    layout: vault_io.VaultLayout,
    new_relations: Sequence[FrameOutgoingRelation],
    cascade_seed: bool,
) -> None:
    """缺失的目标框架按需从 framenet_v17 懒加载物化（失败则保留断链交由自愈检查）"""
    for relation in new_relations:
        if vault_io.load_frame(layout.frames_dir, relation.target_frame) is not None:
            continue
        if not cascade_seed:
            continue
        seed = materialize_native_frame(relation.target_frame)
        if seed is not None:
            vault_io.write_frame(layout.frames_dir, seed)


def _log_overload(frame: FrameDefinition) -> None:
    """U2 触发提示：非种子框架证据切片达到阈值时记录结构化告警"""
    if frame.is_seed or len(frame.source_info_ids) < OVERLOAD_INFO_THRESHOLD:
        return
    LOGGER.warning(
        "frame_overload frame=%s info_count=%d threshold=%d action=split_migrate",
        frame.frame_name,
        len(frame.source_info_ids),
        OVERLOAD_INFO_THRESHOLD,
    )


def update_status(
    layout: vault_io.VaultLayout, frame_name: str, status: Literal["draft", "verified"]
) -> FrameDefinition:
    """U5 准入状态迁移：仅覆盖 status 字段，Core FE/definition 等契约字段保持不变"""
    frame = vault_io.load_frame(layout.frames_dir, frame_name)
    if frame is None:
        raise FileNotFoundError(f"框架 '{frame_name}' 不存在，无法迁移准入状态")
    updated = _rebuild(frame, status=status)
    vault_io.write_frame(layout.frames_dir, updated)
    vault_io.refresh_index(layout.index_path, layout.frames_dir)
    return updated


def enrich_frame(
    layout: vault_io.VaultLayout,
    frame_name: str,
    *,
    new_lex_units: Sequence[str] = (),
    new_relations: Sequence[FrameOutgoingRelation] = (),
    new_info_ids: Sequence[str] = (),
    cascade_seed: bool = True,
) -> FrameDefinition:
    """U1 原地增量丰富：只做幂等并集追加，核心契约字段严格不可变"""
    frame = vault_io.load_frame(layout.frames_dir, frame_name)
    if frame is None:
        raise FileNotFoundError(f"框架 '{frame_name}' 不存在，无法原地增量丰富")
    _ensure_target_frames(layout, new_relations, cascade_seed)
    frames = vault_io.iter_frames(layout.frames_dir)
    for relation in new_relations:
        validate_no_hierarchy_cycle(frames, frame_name, relation.target_frame, relation.relation_type)
    enriched = _rebuild(
        frame,
        lex_units=list(frame.lex_units) + list(new_lex_units),
        relations=merge_relations(frame.relations, new_relations),
        source_info_ids=list(frame.source_info_ids) + list(new_info_ids),
    )
    vault_io.write_frame(layout.frames_dir, enriched)
    vault_io.refresh_index(layout.index_path, layout.frames_dir)
    _log_overload(enriched)
    return enriched


def _validate_child_links(children: Sequence[FrameDefinition], parent_name: str) -> None:
    for child in children:
        links = [
            relation
            for relation in child.relations
            if relation.relation_type in CHILD_LINK_RELATIONS
            and relation.target_frame == parent_name
        ]
        if not links:
            raise ValueError(
                f"子框架 '{child.frame_name}' 缺少指向父框架 '{parent_name}' 的 "
                "Inherits from 或 Subframe of 边"
            )


def _strip_parent(
    parent: FrameDefinition,
    migrated_info_ids: Sequence[str],
    migrated_lex_units: Sequence[str],
) -> FrameDefinition:
    """从父框架精准剥离迁移切片与词元，并守住非空切片与词元下限约束"""
    remaining_ids = [i for i in parent.source_info_ids if i not in set(migrated_info_ids)]
    if not remaining_ids:
        raise ValueError(
            f"父框架 '{parent.frame_name}' 剥离后 source_info_ids 为空，证据切片需由子框架承接"
        )
    remaining_lus = [lu for lu in parent.lex_units if lu not in set(migrated_lex_units)]
    if parent.is_lexical and len(remaining_lus) < MIN_LEX_UNITS_FOR_LEXICAL:
        raise ValueError(
            f"父框架 '{parent.frame_name}' 剥离后词元仅 {len(remaining_lus)} 个，"
            f"低于 is_lexical 下限 {MIN_LEX_UNITS_FOR_LEXICAL}"
        )
    return _rebuild(parent, source_info_ids=remaining_ids, lex_units=remaining_lus)


def split_migrate_frame(
    layout: vault_io.VaultLayout,
    parent_frame_name: str,
    *,
    child_frames: Sequence[FrameDefinition],
    migrated_info_ids: Sequence[str],
    migrated_lex_units: Sequence[str],
) -> None:
    """U2 裂变剥离与迁移：先建子框架，再从父框架精准剥离迁移载荷"""
    parent = vault_io.load_frame(layout.frames_dir, parent_frame_name)
    if parent is None:
        raise FileNotFoundError(f"框架 '{parent_frame_name}' 不存在，无法裂变剥离")
    _validate_child_links(child_frames, parent_frame_name)
    stripped = _strip_parent(parent, migrated_info_ids, migrated_lex_units)
    for child in child_frames:
        vault_io.write_frame(layout.frames_dir, child)
    vault_io.write_frame(layout.frames_dir, stripped)
    vault_io.refresh_index(layout.index_path, layout.frames_dir)


def _remaining_info_ids(frame: FrameDefinition, removed: Set[str]) -> Optional[List[str]]:
    """命中失效切片的框架返回剥离后剩余 ID；未命中返回 None（免落盘）"""
    if not removed.intersection(frame.source_info_ids):
        return None
    return [i for i in frame.source_info_ids if i not in removed]


def on_informations_removed(
    layout: vault_io.VaultLayout,
    removed_info_ids: Sequence[str],
    delete_policy: DeletePolicy = DeletePolicy.PRUNE_EDGES,
) -> List[str]:
    """U4 源变更级联淘汰：剥离失效切片引用并回收归零的领域孤儿框架"""
    from components.internal_knowledge.storage.frame_deleter import delete_frame

    removed = set(removed_info_ids)
    orphans: List[str] = []
    for frame in vault_io.iter_frames(layout.frames_dir):
        remaining = _remaining_info_ids(frame, removed)
        if remaining is None:
            continue
        if not remaining:
            if not frame.is_seed:
                orphans.append(frame.frame_name)
            continue
        vault_io.write_frame(layout.frames_dir, _rebuild(frame, source_info_ids=remaining))
    for orphan in orphans:
        delete_frame(layout, orphan, policy=delete_policy)
    vault_io.refresh_index(layout.index_path, layout.frames_dir)
    return orphans