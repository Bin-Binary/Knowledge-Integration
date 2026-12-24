# /components/internal_knowledge/storage/instance_ingest.py
"""实例层落盘入口：清洗后逐字行 ➔ `InstanceRecord` 草稿（`bind_status=Created`）。

`anno_id` 由 `(source_info_id, line_no, text_raw)` 三元组确定性派生，因此同一批语料
重复投料恒得同一主键，重跑不会产生重复实例；`merge=True` 时按 anno_id 幂等增量追加。

⚠️ 逐字口径铁律（I2）：上游蒸馏单元（`DistilledUnit`）的 `text` 是 **Drain3 模板投影**
（含 `<URL>` / `<NUM>` / `<*>` 占位符），**绝不可**直接写入实例层。落盘一律走
`hydrate_verbatim_lines()`：用 `line_no` 回到**清洗后语料正文**取逐字行，
模板只作为链接层调度提示与 `weight` / `freq` 元数据来源。
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from components.internal_knowledge.schemas.instance import BindStatus, InstanceRecord
from components.internal_knowledge.storage import instance_vault, vault_io

ANNO_ID_PREFIX = "anno_"
ANNO_ID_HEX_LEN = 16


def derive_anno_id(source_info_id: str, line_no: int, text_raw: str) -> str:
    """确定性主键：同 (文件, 行号, 逐字原文) 恒同 anno_id，保证重复投料幂等"""
    seed = f"{source_info_id}\x00{line_no}\x00{text_raw}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:ANNO_ID_HEX_LEN]
    return f"{ANNO_ID_PREFIX}{digest}"


def split_verbatim_lines(body: str) -> List[Tuple[int, str]]:
    """清洗后语料正文 ➔ (1-based 行号, 逐字行) 列表（空行剔除，行号保持原序不重排）"""
    pairs: List[Tuple[int, str]] = []
    for line_no, raw in enumerate(body.split("\n"), start=1):
        verbatim = raw.rstrip("\r")
        if verbatim.strip():
            pairs.append((line_no, verbatim))
    return pairs


def hydrate_verbatim_lines(
    body: str, units: Sequence[Any]
) -> List[Tuple[int, str]]:
    """蒸馏单元句柄 ➔ 清洗后语料逐字行（按 `line_no` 定位，重复行号去重，越界跳过）

    入参 `units` 采用鸭子类型（需具备 `line_no` 属性），避免内部知识库反向依赖蒸馏组件；
    返回顺序按行号升序，供 `build_draft_instances` 直接落盘。
    """
    if not units:
        return []
    line_map = dict(split_verbatim_lines(body))
    picked: List[int] = []
    for unit in units:
        line_no = int(getattr(unit, "line_no", 0) or 0)
        if line_no > 0 and line_no in line_map and line_no not in picked:
            picked.append(line_no)
    return [(line_no, line_map[line_no]) for line_no in sorted(picked)]


def build_draft_instances(
    source_info_id: str,
    lines: Sequence[Tuple[int, str]],
    *,
    freq: int = 0,
    weight: float = 1.0,
    template_id: Optional[str] = None,
) -> List[InstanceRecord]:
    """逐字行批次 ➔ 草稿实例（不含 lu / frame_name / 偏移跨度，交由阶段三回填）"""
    records: List[InstanceRecord] = []
    for line_no, text_raw in lines:
        verbatim = text_raw.rstrip("\r\n")
        if not verbatim.strip():
            continue
        records.append(
            InstanceRecord(
                anno_id=derive_anno_id(source_info_id, line_no, verbatim),
                bind_status=BindStatus.CREATED,
                text_raw=verbatim,
                line_no=line_no,
                template_id=template_id,
                freq=freq,
                weight=weight,
            )
        )
    return records


def merge_records(
    existing: Sequence[InstanceRecord], incoming: Sequence[InstanceRecord]
) -> Tuple[List[InstanceRecord], int]:
    """按 anno_id 去重合并（已存在者保留原绑定状态），按行号稳定排序，返回 (记录, 新增数)"""
    merged: List[InstanceRecord] = list(existing)
    known = {record.anno_id for record in merged}
    added = 0
    for record in incoming:
        if record.anno_id in known:
            continue
        known.add(record.anno_id)
        merged.append(record)
        added += 1
    merged.sort(key=lambda record: (record.line_no, record.anno_id))
    return merged, added


def land_draft_instances(
    layout: vault_io.VaultLayout,
    source_info_id: str,
    lines: Sequence[Tuple[int, str]],
    *,
    merge: bool = True,
    freq: int = 0,
    weight: float = 1.0,
    template_id: Optional[str] = None,
) -> Tuple[Path, int]:
    """清洗后逐字行落盘为实例文件（唯一逐字事实源），返回 (落盘路径, 新增条数)"""
    incoming = build_draft_instances(
        source_info_id,
        lines,
        freq=freq,
        weight=weight,
        template_id=template_id,
    )
    records = incoming
    added = len(incoming)
    existing: List[InstanceRecord] = []
    if merge:
        existing = instance_vault.read_instances(layout, source_info_id)
        records, added = merge_records(existing, incoming)
    path = vault_io.instance_path(layout.instances_dir, source_info_id)
    if merge and added == 0 and records == existing:
        return path, 0
    path = instance_vault.write_instances(layout, source_info_id, records)
    instance_vault.refresh_anno_index(layout)
    return path, added


def land_distilled_instances(
    layout: vault_io.VaultLayout,
    source_info_id: str,
    body: str,
    units: Sequence[Any],
    *,
    merge: bool = True,
) -> Tuple[Path, int]:
    """蒸馏单元 + 清洗后语料正文 ➔ 实例层落盘（模板只供调度，逐字行从正文水合）

    `weight` / `freq` 逐行取自**指向该行的单元**（而非全局最大值），保证统计口径不串味；
    同一行被多个单元命中时取首个（单元已按频次降序输出，首个即最强证据）。
    """
    line_map = dict(split_verbatim_lines(body))
    picked: Dict[int, Any] = {}
    for unit in units:
        line_no = int(getattr(unit, "line_no", 0) or 0)
        if line_no > 0 and line_no in line_map:
            picked.setdefault(line_no, unit)
    incoming: List[InstanceRecord] = []
    for line_no, unit in sorted(picked.items()):
        incoming.extend(
            build_draft_instances(
                source_info_id,
                [(line_no, line_map[line_no])],
                freq=int(getattr(unit, "freq", 0) or 0),
                weight=float(getattr(unit, "weight", 1.0) or 1.0),
            )
        )
    records = incoming
    added = len(incoming)
    existing: List[InstanceRecord] = []
    if merge:
        existing = instance_vault.read_instances(layout, source_info_id)
        records, added = merge_records(existing, incoming)
    path = vault_io.instance_path(layout.instances_dir, source_info_id)
    if merge and added == 0 and records == existing:
        return path, 0
    path = instance_vault.write_instances(layout, source_info_id, records)
    instance_vault.refresh_anno_index(layout)
    return path, added