"""InternalKnowledgeEngine 查询、原生种子初始化与运维辅助实现（内部模块，外部零感知）。"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from components.internal_knowledge.config import FrameKnowledgeConfig, resolve_repo_relative_path
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage
from components.internal_knowledge.storage.framenet_seeder import (
    materialize_native_frame,
    search_native_frames,
)
from components.internal_knowledge.storage.information_archive import (
    INFORMATION_FILE_SUFFIX,
    _split_frontmatter,
)


def find_infos_by_uri(storage: FrameVaultStorage, uri_prefix: str) -> List[str]:
    """按 URI 前缀模糊匹配 information/ 下切片的 source 字段"""
    if not uri_prefix:
        return []
    prefix_lower = uri_prefix.lower()
    matched: List[str] = []
    for path in sorted(storage._layout.information_dir.glob(f"*{INFORMATION_FILE_SUFFIX}")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, _ = _split_frontmatter(text)
        source = str(meta.get("source") or "")
        if source and prefix_lower in source.lower():
            matched.append(str(meta.get("info_id") or path.stem))
    return matched


def export_vault_xml(
    storage: FrameVaultStorage, config: FrameKnowledgeConfig, output_dir: str = ""
) -> Dict[str, Any]:
    """全库已验证框架导出为 FrameNet v17 兼容 XML（单向投影，零回写事实源）"""
    from scripts.export_framenet_xml import (
        build_document,
        validate_roundtrip,
        write_document,
    )

    snapshot = storage.snapshot
    frames = [
        snapshot.frames_by_name[name]
        for name in sorted(snapshot.frames_by_name)
        if snapshot.frames_by_name[name].status != "draft"
    ]
    output_path = resolve_repo_relative_path(output_dir or config.export.xml_output_dir)
    output_path = output_path / config.export.xml_filename
    write_document(build_document(frames), output_path, config.export.xml_indent_chars)
    frame_count, edge_count = validate_roundtrip(output_path, frames)
    return {
        "frame_count": frame_count,
        "edge_count": edge_count,
        "output_path": str(output_path),
    }


def query_native_seeds(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """只读检索本地 framenet_v17 原生候选框架"""
    return search_native_frames(query, limit=limit)


def materialize_native_seeds(
    storage: FrameVaultStorage,
    frame_names: Sequence[str],
    *,
    include_ancestors: bool = True,
) -> List[str]:
    """按框架名列表物化原生种子并落盘（触发 storage.create_frame 自带的级联懒加载）"""
    imported: List[str] = []
    for raw_name in frame_names:
        name = (raw_name or "").strip()
        if not name:
            continue
        frame_def = materialize_native_frame(name)
        if frame_def is None:
            continue
        if not include_ancestors:
            frame_def = frame_def.model_copy(update={"relations": []})
        try:
            storage.create_frame(frame_def)
        except FileExistsError:
            pass
        imported.append(frame_def.frame_name)
    return imported
