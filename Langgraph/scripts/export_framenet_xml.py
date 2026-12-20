# scripts/export_framenet_xml.py
"""离线人向投影：把 frames/<FrameName>.json（SSOT）导出为 FrameNet v17 兼容 XML，并做往返结构校验。

单向派生铁律：本脚本只读 frame_vault，绝不回写事实源；导出目录/文件名/缩进全部来自内聚配置。
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from components.internal_knowledge.config import (
    FrameKnowledgeConfig,
    load_frame_knowledge_config,
    resolve_repo_relative_path,
)
from components.internal_knowledge.schemas.frame import FrameDefinition
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage

FRAMESET_TAG = "frameset"
FRAME_TAG = "frame"
DEFINITION_TAG = "definition"
FE_CONTAINER_TAG = "frameElements"
FE_TAG = "frameElement"
RELATION_CONTAINER_TAG = "frameRelations"
RELATION_TAG = "frameRelation"
LU_CONTAINER_TAG = "lexUnits"
LU_TAG = "lexUnit"
NAME_ATTR = "name"
CORE_TYPE_ATTR = "coreType"
CORE_TYPE_CORE = "Core"
CORE_TYPE_PERIPHERAL = "Peripheral"
RELATION_TYPE_ATTR = "type"
TARGET_FRAME_ATTR = "targetFrameName"
STATUS_ATTR = "status"
DRAFT_STATUS = "draft"
INDENT_UNIT = " "


def _load_frames(vault_root: Path, include_draft: bool) -> List[FrameDefinition]:
    """按框架名升序加载只读快照，默认剔除 draft 草稿（草稿不进生产投影）"""
    storage = FrameVaultStorage(vault_root)
    snapshot = storage.snapshot
    frames = [snapshot.frames_by_name[name] for name in sorted(snapshot.frames_by_name)]
    return [frame for frame in frames if include_draft or frame.status != DRAFT_STATUS]


def _render_frame(parent: ET.Element, frame: FrameDefinition) -> ET.Element:
    """把单个框架定义投影为 FrameNet v17 兼容 <frame> 节点"""
    node = ET.SubElement(parent, FRAME_TAG, {NAME_ATTR: frame.frame_name, STATUS_ATTR: frame.status})
    ET.SubElement(node, DEFINITION_TAG).text = frame.definition
    elements = ET.SubElement(node, FE_CONTAINER_TAG)
    for element in frame.frame_elements:
        core_type = CORE_TYPE_CORE if element.is_core else CORE_TYPE_PERIPHERAL
        fe_node = ET.SubElement(elements, FE_TAG, {NAME_ATTR: element.name, CORE_TYPE_ATTR: core_type})
        ET.SubElement(fe_node, DEFINITION_TAG).text = element.definition
    relations = ET.SubElement(node, RELATION_CONTAINER_TAG)
    for relation in frame.relations:
        ET.SubElement(
            relations,
            RELATION_TAG,
            {RELATION_TYPE_ATTR: relation.relation_type.value, TARGET_FRAME_ATTR: relation.target_frame},
        )
    lex_units = ET.SubElement(node, LU_CONTAINER_TAG)
    for unit in frame.lex_units:
        ET.SubElement(lex_units, LU_TAG, {NAME_ATTR: unit})
    return node


def build_document(frames: Sequence[FrameDefinition]) -> ET.ElementTree:
    """构建整份 frameset 文档（根节点仅含单向派生出的框架节点）"""
    root = ET.Element(FRAMESET_TAG)
    for frame in frames:
        _render_frame(root, frame)
    return ET.ElementTree(root)


def write_document(tree: ET.ElementTree, output_path: Path, indent_chars: int) -> None:
    """缩进后原子写出：先写临时文件再替换，避免半成品污染导出目录"""
    ET.indent(tree, space=INDENT_UNIT * max(indent_chars, 0))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tree.write(temp_path, encoding="utf-8", xml_declaration=True)
    temp_path.replace(output_path)


def validate_roundtrip(output_path: Path, frames: Sequence[FrameDefinition]) -> Tuple[int, int]:
    """往返解析断言：XML 可解析、框架名集合与关系边数与事实源完全一致"""
    parsed = ET.parse(output_path).getroot()
    nodes = parsed.findall(FRAME_TAG)
    names = {node.get(NAME_ATTR) for node in nodes}
    expected_names = {frame.frame_name for frame in frames}
    if names != expected_names:
        missing = sorted(expected_names - names)
        extra = sorted(names - expected_names)
        raise ValueError(f"框架名往返不一致: 缺少={missing} 多出={extra}")
    edge_count = sum(len(node.findall(f"{RELATION_CONTAINER_TAG}/{RELATION_TAG}")) for node in nodes)
    expected_edges = sum(len(frame.relations) for frame in frames)
    if edge_count != expected_edges:
        raise ValueError(f"关系边往返不一致: xml={edge_count} json={expected_edges}")
    return len(names), edge_count


def _resolve_paths(args: argparse.Namespace, config: FrameKnowledgeConfig) -> Tuple[Path, Path]:
    """CLI 显式覆盖优先，否则回退内聚配置（相对路径一律相对 REPO_ROOT 解析）"""
    vault_root = resolve_repo_relative_path(args.vault_root or config.storage.vault_root)
    output_dir = resolve_repo_relative_path(args.output_dir or config.export.xml_output_dir)
    return vault_root, output_dir / config.export.xml_filename


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 入口：加载 -> 投影 -> 原子写出 -> 往返校验，全流程零回写事实源"""
    parser = argparse.ArgumentParser(description="导出 FrameNet v17 兼容 XML 人向投影")
    parser.add_argument("--vault-root", default=None, help="覆盖 frame_vault 数据卷路径")
    parser.add_argument("--output-dir", default=None, help="覆盖 XML 导出目录")
    parser.add_argument("--include-draft", action="store_true", help="显式包含 draft 草稿框架")
    args = parser.parse_args(argv)
    config = load_frame_knowledge_config()
    vault_root, output_path = _resolve_paths(args, config)
    include_draft = args.include_draft or config.export.include_draft
    frames = _load_frames(vault_root, include_draft)
    write_document(build_document(frames), output_path, config.export.xml_indent_chars)
    frame_count, edge_count = validate_roundtrip(output_path, frames)
    print(f"[OK] 已导出 {frame_count} 个框架 / {edge_count} 条关系 -> {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())