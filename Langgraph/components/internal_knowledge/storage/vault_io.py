# /components/internal_knowledge/storage/vault_io.py
"""三层归档共享 I/O 原语：路径契约、原子落盘、框架读写、派生索引与软删除隔离区。"""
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
LEX_UNITS_DIR_NAME = "lex_units"
INSTANCES_DIR_NAME = "instances"
INFORMATION_DIR_NAME = "information"
PUBLISH_DIR_NAME = "publish"
SHADOW_DIR_NAME = ".shadow"
FRAME_INDEX_FILENAME = "frame_index.json"
ANNO_INDEX_FILENAME = "anno_index.json"
FRAME_FILE_SUFFIX = ".json"
LEX_UNIT_FILE_SUFFIX = ".json"
INSTANCE_FILE_SUFFIX = ".jsonl"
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
    """库根目录布局契约：三层归档（场景 / 链接 / 实例）+ 证据层 + 影子发布区共用一份路径事实源"""

    root: Path
    frames_dir: Path
    information_dir: Path
    index_path: Path
    lex_units_dir: Optional[Path] = None
    instances_dir: Optional[Path] = None
    publish_dir: Optional[Path] = None
    shadow_dir: Optional[Path] = None

    def __post_init__(self) -> None:
        """新增目录缺省时按库根推导，保持旧调用点（仅传四字段）继续可用"""
        root = Path(self.root)
        derived = {
            "lex_units_dir": root / LEX_UNITS_DIR_NAME,
            "instances_dir": root / INSTANCES_DIR_NAME,
            "publish_dir": root / PUBLISH_DIR_NAME,
            "shadow_dir": root / SHADOW_DIR_NAME,
        }
        for name, value in derived.items():
            if getattr(self, name) is None:
                object.__setattr__(self, name, value)

    @property
    def anno_index_path(self) -> Path:
        """反向索引 `publish/anno_index.json`：anno_id ➔ 实例定位（C3 校验锚点）"""
        return self.publish_dir / ANNO_INDEX_FILENAME

    def ensure_dirs(self) -> None:
        """幂等物化全部归档目录与影子发布区"""
        for path in (
            self.frames_dir,
            self.information_dir,
            self.lex_units_dir,
            self.instances_dir,
            self.publish_dir,
            self.shadow_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def frame_path(frames_dir: Path, frame_name: str) -> Path:
    """框架名 ➔ frames/<FrameName>.json 物理路径（SSOT 文件名绑定）"""
    return frames_dir / f"{frame_name}{FRAME_FILE_SUFFIX}"


def lex_unit_path(lex_units_dir: Path, lu_name: str) -> Path:
    """词元主键 ➔ lex_units/<lu>.json 物理路径（文件名与 name 严格同名绑定）"""
    return lex_units_dir / f"{lu_name}{LEX_UNIT_FILE_SUFFIX}"


def instance_path(instances_dir: Path, source_info_id: str) -> Path:
    """切片主键 ➔ instances/<source_info_id>.jsonl 物理路径（文件名即外键）"""
    return instances_dir / f"{source_info_id}{INSTANCE_FILE_SUFFIX}"


def write_atomic(path: Path, text: str, staging_dir: Optional[Path] = None) -> None:
    """单文件写入：临时文件落盘后 os.replace 原子替换；staging_dir 存在时经影子区中转"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if staging_dir is None:
        temp_path = path.with_name(path.name + TEMP_FILE_SUFFIX)
    else:
        staging_dir.mkdir(parents=True, exist_ok=True)
        temp_path = staging_dir / f"{path.parent.name}__{path.name}{TEMP_FILE_SUFFIX}"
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