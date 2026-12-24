# /components/internal_knowledge/storage/vault_projection.py
"""三层投影重建：instances/ 唯一事实源 ➔ 场景层指针 + 链接层代表样本 + publish/anno_index.json。

投影只读事实源、单向派生（禁止反向写入实例层），可全量重建；
派生结果与落盘一致时跳过写入，保证重建幂等且不抖动 mtime。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from components.internal_knowledge.schemas.frame import FrameDefinition
from components.internal_knowledge.schemas.instance import BindStatus, InstanceRecord
from components.internal_knowledge.schemas.lex_unit import (
    MAX_ANNOTATIONS_PER_LU,
    LexAnnotation,
    LexLabel,
    LexUnitDefinition,
)
from components.internal_knowledge.storage import instance_vault, lex_unit_vault, vault_io

FE_PLACEHOLDER = "<*>"
URL_PATTERN = re.compile(r"(?:https?|ftp)://[^\s'\"<>)]+")
TS_PATTERN = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
NUM_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\b")
CONSUMABLE_STATUSES = frozenset({BindStatus.FINISHED_INITIAL, BindStatus.VERIFIED})


@dataclass
class ProjectionReport:
    """重建结果：干净底座的判据是「无违规 + 无孤儿框架」"""

    anno_index_rebuilt: bool = False
    updated_frames: List[str] = field(default_factory=list)
    updated_lex_units: List[str] = field(default_factory=list)
    orphan_frames: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return not self.violations and not self.orphan_frames


def templateize(record: InstanceRecord) -> str:
    """实例逐字原文 ➔ 链接层模板化文本（FE 槽位值折叠为 `<*>`，URL/TS/NUM 归一为占位符）"""
    text = record.text_raw
    for label in sorted(record.labels, key=lambda item: item.start, reverse=True):
        text = f"{text[: label.start]}{FE_PLACEHOLDER}{text[label.end :]}"
    text = URL_PATTERN.sub("<URL>", text)
    text = TS_PATTERN.sub("<TS>", text)
    return NUM_PATTERN.sub("<NUM>", text)


def _build_annotation(
    source_info_id: str, record: InstanceRecord, frame_name: str
) -> LexAnnotation:
    labels: List[LexLabel] = []
    if record.target is not None:
        labels.append(LexLabel(target=record.target.span_text, lu=record.lu))
    labels.extend(
        LexLabel(frame=frame_name, fe=label.fe, span=label.span_text)
        for label in record.labels
        if label.fe is not None
    )
    return LexAnnotation(
        anno_id=record.anno_id,
        source_info_id=source_info_id,
        frame_name=frame_name,
        text=templateize(record),
        labels=labels,
    )


def _has_consumable_evidence(
    layout: vault_io.VaultLayout, source_info_ids: Sequence[str]
) -> bool:
    """框架缓存句柄是否仍可解析到实例文件（可被 Q2 水合消费即不算孤儿）"""
    instances_dir = layout.instances_dir
    if instances_dir is None:
        return False
    return any(
        vault_io.instance_path(instances_dir, info_id).is_file()
        for info_id in source_info_ids
    )


def _rebuild_frame_pointers(
    layout: vault_io.VaultLayout,
    records_by_source: Dict[str, List[InstanceRecord]],
    report: ProjectionReport,
) -> None:
    """按实例行 `frame_name` 聚合覆盖场景层 `source_info_ids` 派生只读缓存"""
    derived = instance_vault.derive_source_info_ids(records_by_source)
    for frame in vault_io.iter_frames(layout.frames_dir):
        target_ids = derived.get(frame.frame_name, [])
        if not target_ids:
            if not frame.is_seed and not _has_consumable_evidence(
                layout, frame.source_info_ids
            ):
                report.orphan_frames.append(frame.frame_name)
            continue
        if frame.source_info_ids == target_ids:
            continue
        payload = {**frame.model_dump(), "source_info_ids": target_ids}
        vault_io.write_frame(layout.frames_dir, FrameDefinition.model_validate(payload))
        report.updated_frames.append(frame.frame_name)


def _rebuild_lex_units(
    layout: vault_io.VaultLayout,
    records_by_source: Dict[str, List[InstanceRecord]],
    report: ProjectionReport,
) -> None:
    """按 (lu, frame) 重算链接层代表样本（每框架 ≤ 20 条）与配价命中总数缓存"""
    units, violations = lex_unit_vault.scan_lex_units(layout.lex_units_dir)
    report.violations.extend(violations)
    for lu_name, unit in units.items():
        bound = set(unit.bound_frame_names)
        grouped: Dict[str, List[Tuple[str, InstanceRecord]]] = {}
        for source_info_id, records in records_by_source.items():
            for record in records:
                if record.lu != lu_name or record.bind_status not in CONSUMABLE_STATUSES:
                    continue
                if record.frame_name is None:
                    continue
                if record.frame_name not in bound:
                    report.violations.append(
                        f"实例 '{record.anno_id}' 的框架 '{record.frame_name}' "
                        f"未绑定到词元 '{lu_name}'（违反 C2）"
                    )
                    continue
                grouped.setdefault(record.frame_name, []).append((source_info_id, record))
        annotations: List[LexAnnotation] = []
        totals: Dict[str, int] = {}
        for frame_name, items in grouped.items():
            totals[frame_name] = len(items)
            picked = sorted(
                items, key=lambda pair: (-pair[1].weight, pair[1].line_no, pair[1].anno_id)
            )[:MAX_ANNOTATIONS_PER_LU]
            annotations.extend(
                _build_annotation(source_info_id, record, frame_name)
                for source_info_id, record in picked
            )
        payload = {
            **unit.model_dump(),
            "annotations": [annotation.model_dump() for annotation in annotations],
            "valences": [
                valence.model_copy(
                    update={"total_annotated": totals.get(valence.frame_name, 0)}
                ).model_dump()
                for valence in unit.valences
            ],
        }
        updated = LexUnitDefinition.model_validate(payload)
        if updated == unit:
            continue
        lex_unit_vault.write_lex_unit(layout, updated)
        report.updated_lex_units.append(lu_name)


def rebuild_projections(layout: vault_io.VaultLayout) -> ProjectionReport:
    """全量重建三层投影：实例层未启用时直接返回空报告（存量库零副作用）"""
    report = ProjectionReport()
    if not instance_vault.instance_layer_active(layout):
        return report
    records_by_source, violations = instance_vault.scan_instances(layout)
    report.violations.extend(violations)
    _, report.anno_index_rebuilt = instance_vault.refresh_anno_index(layout, records_by_source)
    _rebuild_frame_pointers(layout, records_by_source, report)
    _rebuild_lex_units(layout, records_by_source, report)
    return report