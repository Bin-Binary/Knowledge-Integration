# /components/internal_knowledge/storage/vault_io.py
"""双层归档共享 I/O 原语：路径契约、原子落盘、框架读写、派生索引与软删除隔离区。"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from components.internal_knowledge.schemas.frame import FrameDefinition

FRAMES_DIR_NAME = "frames"
INFORMATION_DIR_NAME = "information"
FRAME_INDEX_FILENAME = "frame_index.json"
FRAME_FILE_SUFFIX = ".json"
INDEX_SCHEMA_VERSION = "v1"
TEMP_FILE_SUFFIX = ".tmp"
TRASH_DIR_NAME = ".trash"
TRASH_TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"
SOURCE_FRAMENET = "framenet_v17"
SOURCE_DOMAIN = "domain_extracted"
SUMMARY_MAX_CHARS = 120
SUMMARY_ELLIPSIS = "..."


@dataclass(frozen=True)
class VaultLayout:
    """库根目录布局契约：所有读写算子共用同一份路径事实源"""

    root: Path
    frames_dir: Path
    information_dir: Path
    index_path: Path


def frame_path(frames_dir: Path, frame_name: str) -> Path:
    """框架名 ➔ frames/<FrameName>.json 物理路径（SSOT 文件名绑定）"""
    return frames_dir / f"{frame_name}{FRAME_FILE_SUFFIX}"


def write_atomic(path: Path, text: str) -> None:
    """单文件写入：.tmp 落盘后 os.replace 原子替换"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + TEMP_FILE_SUFFIX)
    temp_path.write_text(text, encoding="utf-8")
    os.replace(temp_path, path)


def load_frame(frames_dir: Path, frame_name: str) -> Optional[FrameDefinition]:
    """按名水合框架；文件缺失或内容损坏时返回 None"""
    path = frame_path(frames_dir, frame_name)
    if not path.exists():
        return None
    try:
        return FrameDefinition.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def iter_frames(frames_dir: Path) -> List[FrameDefinition]:
    """全量扫描 frames/ 目录（按文件名排序，损坏文件静默跳过）"""
    frames: List[FrameDefinition] = []
    for path in sorted(frames_dir.glob(f"*{FRAME_FILE_SUFFIX}")):
        frame = load_frame(frames_dir, path.stem)
        if frame is not None:
            frames.append(frame)
    return frames


def write_frame(frames_dir: Path, frame: FrameDefinition) -> None:
    """框架定义原子落盘（JSON 缩进 2，保留中文）"""
    write_atomic(
        frame_path(frames_dir, frame.frame_name),
        json.dumps(frame.model_dump(mode="json"), ensure_ascii=False, indent=2),
    )


def summarize(definition: str) -> str:
    """目录摘要：折叠空白并截断到 SUMMARY_MAX_CHARS"""
    text = " ".join(definition.split())
    if len(text) <= SUMMARY_MAX_CHARS:
        return text
    return text[:SUMMARY_MAX_CHARS].rstrip() + SUMMARY_ELLIPSIS


def summary_entry(frame: FrameDefinition) -> Dict[str, Any]:
    """注册表单条目录项（不含完整定义，供抽取阶段防重对齐）"""
    return {
        "summary": summarize(frame.definition),
        "is_lexical": frame.is_lexical,
        "status": frame.status,
        "core_fes": [element.name for element in frame.core_elements],
        "lu_count": len(frame.lex_units),
        "source": SOURCE_FRAMENET if frame.is_seed else SOURCE_DOMAIN,
    }


def build_index_payload(frames: Iterable[FrameDefinition]) -> Dict[str, Any]:
    """由框架集合派生只读注册表负载"""
    entries = {frame.frame_name: summary_entry(frame) for frame in frames}
    return {
        "schema_version": INDEX_SCHEMA_VERSION,
        "total_frames": len(entries),
        "frames": entries,
    }


def refresh_index(index_path: Path, frames_dir: Path) -> Dict[str, Any]:
    """全量扫描后原子重写 frame_index.json，返回新负载"""
    payload = build_index_payload(iter_frames(frames_dir))
    write_atomic(index_path, json.dumps(payload, ensure_ascii=False, indent=2))
    return payload


def ensure_index(index_path: Path, frames_dir: Path) -> Dict[str, Any]:
    """自愈：注册表缺失、损坏或与实际框架数量不一致时全量重建"""
    frame_count = len(list(frames_dir.glob(f"*{FRAME_FILE_SUFFIX}")))
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if (
        isinstance(data, dict)
        and data.get("schema_version") == INDEX_SCHEMA_VERSION
        and data.get("total_frames") == frame_count
    ):
        return data
    return refresh_index(index_path, frames_dir)


def trash_target(root: Path, subdir: str, filename: str) -> Path:
    """软删除目标：<root>/.trash/<YYYYMMDD_HHMMSS>/<subdir>/<filename>"""
    stamp = datetime.now().strftime(TRASH_TIMESTAMP_FORMAT)
    return root / TRASH_DIR_NAME / stamp / subdir / filename


def move_to_trash(root: Path, path: Path, subdir: str) -> Path:
    """把实体移入隔离区，返回隔离区路径（可恢复，非破坏性）"""
    target = trash_target(root, subdir, path.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(target))
    return target