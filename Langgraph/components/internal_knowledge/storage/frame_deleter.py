# /components/internal_knowledge/storage/frame_deleter.py
"""删除阶段算子：D1/D2 入边分析与拓扑重写 + D3 独占切片 GC + D4 种子保护 + 软删除隔离区。"""
from __future__ import annotations

from typing import List, Sequence, Set

from components.internal_knowledge.schemas.frame import (
    SEED_SOURCE_ID,
    DeletePolicy,
    FrameDefinition,
    FrameInUseError,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.storage import instance_vault, vault_io
from components.internal_knowledge.storage.frame_topology import merge_relations
from components.internal_knowledge.storage.information_archive import information_path


def _referencing_frames(
    frames: Sequence[FrameDefinition], frame_name: str
) -> List[FrameDefinition]:
    """D1 入边分析：relations 中 target_frame == frame_name 的全部上游框架"""
    return [
        frame
        for frame in frames
        if frame.frame_name != frame_name
        and any(relation.target_frame == frame_name for relation in frame.relations)
    ]


def _grandparents(frame: FrameDefinition) -> List[str]:
    """被删框架自身的 Inherits from 目标父框架集合（重挂载落点）"""
    return [
        relation.target_frame
        for relation in frame.relations
        if relation.relation_type is FrameRelationType.INHERITANCE
    ]


def _prune_relations(
    frame: FrameDefinition, frame_name: str
) -> List[FrameOutgoingRelation]:
    """强制剥离：移除所有指向被删框架的出边"""
    return [relation for relation in frame.relations if relation.target_frame != frame_name]


def _reparent_relations(
    frame: FrameDefinition, frame_name: str, grandparents: Sequence[str]
) -> List[FrameOutgoingRelation]:
    """继承重挂载：Inherits from 入边改指祖父框架（防自环+去重），其余入边剥离"""
    rewritten = _prune_relations(frame, frame_name)
    for relation in frame.relations:
        if relation.target_frame != frame_name:
            continue
        if relation.relation_type is not FrameRelationType.INHERITANCE:
            continue
        for grandparent in grandparents:
            if grandparent == frame.frame_name:
                continue
            rewritten.append(
                FrameOutgoingRelation(
                    relation_type=FrameRelationType.INHERITANCE,
                    target_frame=grandparent,
                    note=relation.note,
                )
            )
    return merge_relations(rewritten, ())


def _rewrite_upstreams(
    layout: vault_io.VaultLayout,
    referencing: Sequence[FrameDefinition],
    frame_name: str,
    grandparents: Sequence[str],
    policy: DeletePolicy,
) -> None:
    """D2 上游拓扑重写：修改后的上游框架逐个原子落盘"""
    for frame in referencing:
        relations = (
            _prune_relations(frame, frame_name)
            if policy is DeletePolicy.PRUNE_EDGES
            else _reparent_relations(frame, frame_name, grandparents)
        )
        payload = frame.model_dump(mode="python")
        payload["relations"] = relations
        vault_io.write_frame(layout.frames_dir, FrameDefinition.model_validate(payload))


def _remove_frame_file(
    layout: vault_io.VaultLayout, frame_name: str, hard_delete: bool
) -> None:
    path = vault_io.frame_path(layout.frames_dir, frame_name)
    if hard_delete:
        path.unlink(missing_ok=True)
        return
    vault_io.move_to_trash(layout.root, path, vault_io.FRAMES_DIR_NAME)


def _slice_path(layout: vault_io.VaultLayout, info_id: str):
    """证据切片路径：实例层启用时指向 instances/<id>.jsonl，否则回落 legacy 信息层"""
    if instance_vault.instance_layer_active(layout):
        return vault_io.instance_path(layout.instances_dir, info_id)
    return information_path(layout.information_dir, info_id)


def _slice_dir_name(layout: vault_io.VaultLayout) -> str:
    return (
        vault_io.INSTANCES_DIR_NAME
        if instance_vault.instance_layer_active(layout)
        else vault_io.INFORMATION_DIR_NAME
    )


def _gc_informations(
    layout: vault_io.VaultLayout, info_ids: Sequence[str], hard_delete: bool
) -> List[str]:
    """D3 独占切片回收：全局引用计数归零的切片移入隔离区或物理删除"""
    collected: List[str] = []
    dir_name = _slice_dir_name(layout)
    for info_id in info_ids:
        path = _slice_path(layout, info_id)
        if not path.exists():
            continue
        if hard_delete:
            path.unlink()
        else:
            vault_io.move_to_trash(layout.root, path, dir_name)
        collected.append(info_id)
    return collected


def delete_frame(
    layout: vault_io.VaultLayout,
    frame_name: str,
    *,
    policy: DeletePolicy = DeletePolicy.RESTRICT,
    force_seed: bool = False,
    hard_delete: bool = False,
) -> List[str]:
    """删除阶段 5 步原子事务，返回同步回收的独占 info_id 列表"""
    frame = vault_io.load_frame(layout.frames_dir, frame_name)
    if frame is None:
        return []
    if frame.is_seed and not force_seed:
        raise PermissionError("原生 FrameNet 种子框架受保护，禁止删除")
    others = [f for f in vault_io.iter_frames(layout.frames_dir) if f.frame_name != frame_name]
    referencing = _referencing_frames(others, frame_name)
    if referencing and policy is DeletePolicy.RESTRICT:
        raise FrameInUseError(frame_name, [f.frame_name for f in referencing])
    if referencing:
        _rewrite_upstreams(layout, referencing, frame_name, _grandparents(frame), policy)
    _remove_frame_file(layout, frame_name, hard_delete)
    referenced: Set[str] = {i for f in vault_io.iter_frames(layout.frames_dir) for i in f.source_info_ids}
    exclusive = [
        i for i in dict.fromkeys(frame.source_info_ids) if i != SEED_SOURCE_ID and i not in referenced
    ]
    collected = _gc_informations(layout, exclusive, hard_delete)
    vault_io.refresh_index(layout.index_path, layout.frames_dir)
    return collected


def delete_informations(
    layout: vault_io.VaultLayout, info_ids: Sequence[str], *, hard_delete: bool = False
) -> List[str]:
    """证据切片删除入口：物理回收后自动触发 U4 级联淘汰，返回被回收的孤儿框架名"""
    from components.internal_knowledge.storage.frame_updater import on_informations_removed

    dir_name = _slice_dir_name(layout)
    for info_id in dict.fromkeys(info_ids):
        path = _slice_path(layout, info_id)
        if not path.exists():
            continue
        if hard_delete:
            path.unlink()
        else:
            vault_io.move_to_trash(layout.root, path, dir_name)
    return on_informations_removed(layout, info_ids)