# /components/internal_knowledge/storage/instance_vault.py
"""实例层 I/O 与派生投影：instances/<source_info_id>.jsonl 是唯一逐字事实源。

派生投影（可全量重建，绝不反向写入事实源）：
- `publish/anno_index.json`：anno_id ➔ 实例定位，供闸门 O(1) 复核；
- 场景层 `source_info_ids`：由实例行 `frame_name` 聚合而成的只读缓存。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from components.internal_knowledge.schemas.instance import (
    InstanceRecord,
    parse_instance_line,
    render_instance_line,
)
from components.internal_knowledge.storage import vault_io


def iter_instance_ids(instances_dir: Path) -> List[str]:
    """枚举实例层文件名（即 source_info_id），按字典序稳定排序"""
    if not instances_dir.is_dir():
        return []
    suffix = vault_io.INSTANCE_FILE_SUFFIX
    return sorted(path.name[: -len(suffix)] for path in instances_dir.glob(f"*{suffix}"))


def instance_layer_active(layout: vault_io.VaultLayout) -> bool:
    """实例层是否已启用（存在任意 .jsonl）；未启用时场景层沿用 v1 指针，禁止清空"""
    return bool(iter_instance_ids(layout.instances_dir))


def read_instances(
    layout: vault_io.VaultLayout, source_info_id: str
) -> List[InstanceRecord]:
    """按文件名流式读取单份实例文件（空行跳过，损坏行抛 ValueError 交由上层登记）"""
    path = vault_io.instance_path(layout.instances_dir, source_info_id)
    if not path.is_file():
        return []
    records: List[InstanceRecord] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        record = parse_instance_line(line)
        if record is not None:
            records.append(record)
    return records


def write_instances(
    layout: vault_io.VaultLayout,
    source_info_id: str,
    records: List[InstanceRecord],
) -> Path:
    """整份原子重写实例文件（JSON Lines，经影子发布区中转），返回落盘路径"""
    path = vault_io.instance_path(layout.instances_dir, source_info_id)
    body = "\n".join(render_instance_line(record) for record in records)
    vault_io.write_atomic(
        path, f"{body}\n" if body else "", staging_dir=layout.shadow_dir
    )
    return path


def scan_instances(
    layout: vault_io.VaultLayout,
) -> Tuple[Dict[str, List[InstanceRecord]], List[str]]:
    """全量扫描实例层：返回「文件主键 ➔ 记录列表」与损坏行 / 跨文件重复 anno_id 明细"""
    records_by_source: Dict[str, List[InstanceRecord]] = {}
    violations: List[str] = []
    anno_owner: Dict[str, str] = {}
    for source_info_id in iter_instance_ids(layout.instances_dir):
        path = vault_io.instance_path(layout.instances_dir, source_info_id)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            violations.append(f"instances/{source_info_id}.jsonl 不可读：{exc}")
            continue
        records: List[InstanceRecord] = []
        for line_no, line in enumerate(lines, start=1):
            try:
                record = parse_instance_line(line)
            except ValueError as exc:
                violations.append(
                    f"instances/{source_info_id}.jsonl 第 {line_no} 行不可解析：{exc}"
                )
                continue
            if record is None:
                continue
            owner = anno_owner.get(record.anno_id)
            if owner is not None and owner != source_info_id:
                violations.append(
                    f"anno_id '{record.anno_id}' 在 '{owner}' 与 '{source_info_id}' 中重复"
                )
            anno_owner.setdefault(record.anno_id, source_info_id)
            records.append(record)
        records_by_source[source_info_id] = records
    return records_by_source, violations


def derive_source_info_ids(
    records_by_source: Dict[str, List[InstanceRecord]]
) -> Dict[str, List[str]]:
    """实例行 frame_name 聚合 ➔ 场景层 source_info_ids 派生只读缓存"""
    derived: Dict[str, List[str]] = {}
    for source_info_id, records in records_by_source.items():
        for record in records:
            if not record.frame_name:
                continue
            ids = derived.setdefault(record.frame_name, [])
            if source_info_id not in ids:
                ids.append(source_info_id)
    return derived


def build_anno_index(
    records_by_source: Dict[str, List[InstanceRecord]]
) -> Dict[str, Dict[str, Any]]:
    """anno_id ➔ 实例定位（lu / frame_name / 文件外键 / 行号）反向索引负载"""
    payload: Dict[str, Dict[str, Any]] = {}
    for source_info_id, records in records_by_source.items():
        for record in records:
            payload[record.anno_id] = {
                "lu": record.lu,
                "source_info_id": source_info_id,
                "line_no": record.line_no,
                "frame_name": record.frame_name,
            }
    return payload


def load_anno_index(layout: vault_io.VaultLayout) -> Dict[str, Dict[str, Any]]:
    """读取反向索引；缺失或损坏时返回空字典（由自愈重建兜底）"""
    try:
        data = json.loads(layout.anno_index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def refresh_anno_index(
    layout: vault_io.VaultLayout,
    records_by_source: Optional[Dict[str, List[InstanceRecord]]] = None,
) -> Tuple[Dict[str, Dict[str, Any]], bool]:
    """重建 `publish/anno_index.json`：负载一致时不重写，返回 (负载, 是否重建)"""
    if records_by_source is None:
        records_by_source, _ = scan_instances(layout)
    payload = build_anno_index(records_by_source)
    if load_anno_index(layout) == payload:
        return payload, False
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    vault_io.write_atomic(layout.anno_index_path, text, staging_dir=layout.shadow_dir)
    return payload, True