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
from components.internal_knowledge.storage import instance_vault, lex_unit_vault, vault_io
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
    """检查 source_info_ids（跳过原生种子标记）是否有实体锚点。

    实例层启用后 `source_info_id` 即 `instances/<id>.jsonl` 文件名，逐字事实自足；
    未启用时回落 legacy 信息层，保证存量库与过渡期行为不变。
    """
    if instance_vault.instance_layer_active(layout):
        available = set(instance_vault.iter_instance_ids(layout.instances_dir))
    else:
        available = {
            path.name[: -len(INFORMATION_FILE_SUFFIX)]
            for path in layout.information_dir.glob(f"*{INFORMATION_FILE_SUFFIX}")
        }
    missing: List[str] = []
    for frame in frames:
        for info_id in frame.source_info_ids:
            if info_id == SEED_SOURCE_ID:
                continue
            if info_id not in available:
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


def _check_lex_layer(
    layout: vault_io.VaultLayout,
    frames: List[FrameDefinition],
    anno_owner: Dict[str, str],
) -> List[str]:
    """C1 断指针 / C4 跨层串扰：链接层代表样本必须双向落到实例层与场景层"""
    violations: List[str] = []
    units, unit_violations = lex_unit_vault.scan_lex_units(layout.lex_units_dir)
    violations.extend(unit_violations)
    frame_names = {frame.frame_name for frame in frames}
    for lu_name, unit in units.items():
        for annotation in unit.annotations:
            owner = anno_owner.get(annotation.anno_id)
            if owner is None:
                violations.append(
                    f"C1 断指针：lex_units/{lu_name}.json 的 anno_id '{annotation.anno_id}' "
                    "在实例层不存在"
                )
                continue
            if owner != annotation.source_info_id:
                violations.append(
                    f"C4 跨层串扰：anno_id '{annotation.anno_id}' 链接层指向 "
                    f"'{annotation.source_info_id}'，实例层实际位于 '{owner}'"
                )
            if annotation.frame_name not in frame_names:
                violations.append(
                    f"C4 跨层串扰：anno_id '{annotation.anno_id}' 挂到场景层缺失的框架 "
                    f"'{annotation.frame_name}'"
                )
    return violations


def _check_instance_layer(
    layout: vault_io.VaultLayout,
    frames: List[FrameDefinition],
) -> Tuple[List[str], List[str], Dict[str, List[instance_vault.InstanceRecord]]]:
    """C5 偏移漂移 + C4 派生缓存漂移：实例层逐字复核并按聚合结果校正 source_info_ids

    实例层自身即唯一逐字事实源，行号上限校验仅在 legacy 信息层仍存在时执行；
    信息层退役后 `line_no` 降级为尽力而为的溯源元数据，C5 只保留「跨度与 text_raw 逐字一致」
    这条自足半条（已由 `InstanceRecord` 模型内置校验）。
    """
    violations: List[str] = []
    records_by_source, scan_violations = instance_vault.scan_instances(layout)
    violations.extend(scan_violations)
    for source_info_id, records in records_by_source.items():
        info_file = information_path(layout.information_dir, source_info_id)
        if not info_file.is_file():
            continue
        line_count = len(info_file.read_text(encoding="utf-8").splitlines())
        for record in records:
            if record.line_no > line_count:
                violations.append(
                    f"C5 偏移漂移：anno_id '{record.anno_id}' 行号 {record.line_no} "
                    f"越出切片 '{source_info_id}' 的 {line_count} 行"
                )
    derived = instance_vault.derive_source_info_ids(records_by_source)
    fixed: List[str] = []
    for frame in frames:
        expected = derived.get(frame.frame_name, [])
        if list(frame.source_info_ids) == expected:
            continue
        if not expected:
            # 实例层尚无任何记录绑定到该框架（阶段一 draft 未回填的合法过渡态）：
            # 缓存句柄是否可解析由 `missing_info_refs`（C2）负责，零证据框架由
            # `ProjectionReport.orphan_frames` 暴露给 D1/D2 决策，此处不重复报违规。
            continue
        healed_frame = frame.model_copy(update={"source_info_ids": expected})
        vault_io.write_frame(layout.frames_dir, healed_frame)
        fixed.append(frame.frame_name)
    return violations, fixed, records_by_source


def _check_anno_index(
    layout: vault_io.VaultLayout,
    records_by_source: Dict[str, List[instance_vault.InstanceRecord]],
) -> Tuple[List[str], bool]:
    """C3 投影失联：反向索引必须与实例层全量 anno_id 一一对应，否则重建"""
    violations: List[str] = []
    expected = instance_vault.build_anno_index(records_by_source)
    if not layout.anno_index_path.is_file():
        _, rebuilt = instance_vault.refresh_anno_index(layout, records_by_source)
        return violations, rebuilt
    actual = instance_vault.load_anno_index(layout)
    for anno_id, entry in actual.items():
        if anno_id not in expected:
            violations.append(
                f"C3 投影失联：publish/anno_index.json 中的 anno_id '{anno_id}' 在实例层不存在"
            )
        elif entry.get("source_info_id") != expected[anno_id]["source_info_id"]:
            violations.append(
                f"C3 投影失联：anno_id '{anno_id}' 反向索引与实例层文件不一致"
            )
    for anno_id in expected:
        if anno_id not in actual:
            violations.append(
                f"C3 投影失联：实例层 anno_id '{anno_id}' 未被反向索引覆盖"
            )
    _, rebuilt = instance_vault.refresh_anno_index(layout, records_by_source)
    return violations, rebuilt


def verify_integrity(
    layout: vault_io.VaultLayout, auto_heal_seeds: bool = True
) -> HealthReport:
    """全量扫描三层归档：自愈种子与断链、校正派生缓存、重建注册表与反向索引"""
    frames = vault_io.iter_frames(layout.frames_dir)
    healed, dangling = _heal_relations(layout, frames, auto_heal_seeds)
    if healed:
        frames = vault_io.iter_frames(layout.frames_dir)
    missing = _missing_info_refs(layout, frames)
    instance_active = instance_vault.instance_layer_active(layout)

    layer_violations: List[str] = []
    derived_fixed: List[str] = []
    anno_rebuilt = False
    if instance_active:
        violations, derived_fixed, records_by_source = _check_instance_layer(layout, frames)
        layer_violations.extend(violations)
        anno_owner = {
            record.anno_id: source_info_id
            for source_info_id, records in records_by_source.items()
            for record in records
        }
        layer_violations.extend(_check_lex_layer(layout, frames, anno_owner))
        index_violations, anno_rebuilt = _check_anno_index(layout, records_by_source)
        layer_violations.extend(index_violations)
        if derived_fixed:
            frames = vault_io.iter_frames(layout.frames_dir)

    rebuilt = not _index_matches(layout, frames)
    if rebuilt:
        vault_io.refresh_index(layout.index_path, layout.frames_dir)
    total_informations = (
        len(instance_vault.iter_instance_ids(layout.instances_dir))
        if instance_active
        else len(list(layout.information_dir.glob(f"*{INFORMATION_FILE_SUFFIX}")))
    )
    return HealthReport(
        is_healthy=not dangling and not missing and not layer_violations,
        total_frames=len(frames),
        total_informations=total_informations,
        healed_seeds=healed,
        dangling_relations=dangling,
        missing_info_refs=missing,
        index_rebuilt=rebuilt,
        layer_violations=layer_violations,
        derived_cache_fixed=derived_fixed,
        anno_index_rebuilt=anno_rebuilt,
    )