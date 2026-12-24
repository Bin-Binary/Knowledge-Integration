"""InternalKnowledgeEngine 查询、原生种子初始化与运维辅助实现（内部模块，外部零感知）。"""
from __future__ import annotations

import re
from pathlib import Path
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


POS_SUFFIX_MAP = {
    "V": "v", "VERB": "v", "N": "n", "NOUN": "n", "A": "a", "ADJ": "a",
    "ADJECTIVE": "a", "R": "r", "ADV": "adv", "ADVERB": "adv", "S": "s",
}
_LU_SUFFIX_RE = re.compile(r"\.(?:v|n|a|r|s|adv)$")


def normalize_lex_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """词元载荷确定性归一：小写化 / 空白与非法字符转下划线 / 缺失词性后缀按 pos 补齐"""
    data = dict(payload)
    raw_name = str(data.get("name") or "").strip()
    cleaned = re.sub(r"[^A-Za-z0-9_'\-.]", "_", raw_name).strip("_")
    if not cleaned:
        raise ValueError(
            f"词元 name 非法（需 ASCII 词形，如 pivot.n）: {raw_name!r}"
        )
    if not _LU_SUFFIX_RE.search(cleaned):
        pos = str(data.get("pos") or "").strip().upper()
        cleaned = f"{cleaned}.{POS_SUFFIX_MAP.get(pos, 'n')}"
    data["name"] = cleaned
    return data


CORPUS_TEXT_SUFFIXES = frozenset(
    {
        ".md",
        ".markdown",
        ".txt",
        ".text",
        ".log",
        ".out",
        ".rst",
        ".adoc",
        ".csv",
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
    }
)


def expand_corpus_paths(corpus_path: str, workspace_root: str = ".") -> List[Path]:
    """语料路径 ➔ 确定性文件清单（相对路径按工作区根解析；目录按相对路径字典序展开，仅收文本后缀）"""
    candidate = Path(corpus_path).expanduser()
    path = (
        candidate.resolve()
        if candidate.is_absolute()
        else (Path(workspace_root).expanduser().resolve() / candidate).resolve()
    )
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise FileNotFoundError(f"语料路径不存在: {corpus_path}")
    files = sorted(
        (
            item
            for item in path.rglob("*")
            if item.is_file() and item.suffix.lower() in CORPUS_TEXT_SUFFIXES
        ),
        key=lambda item: item.relative_to(path).as_posix(),
    )
    if not files:
        raise FileNotFoundError(f"目录中未找到可投料文本语料: {corpus_path}")
    stems = [item.stem for item in files]
    duplicates = sorted({stem for stem in stems if stems.count(stem) > 1})
    if duplicates:
        raise ValueError(
            f"目录内存在同名语料文件（文件名即实例主键），请先重命名: {duplicates}"
        )
    return files


def merge_landing_reports(
    corpus_path: str, reports: Sequence[Dict[str, Any]]
) -> Dict[str, Any]:
    """多份投料结果聚合：候选词元按权重跨文件合并，逐字样本按权重取样，供 AI 一次建模决策"""
    samples: List[Dict[str, Any]] = []
    candidates: Dict[str, Dict[str, Any]] = {}
    for report in reports:
        sid = str(report.get("source_info_id", ""))
        for sample in report.get("samples", []):
            samples.append({**sample, "source_info_id": sid})
        for item in report.get("lu_candidates", []):
            lu = str(item.get("lu", ""))
            if not lu:
                continue
            current = candidates.get(lu)
            if current is None:
                candidates[lu] = {
                    **item,
                    "sources": list(item.get("sources", [])),
                    "examples": list(item.get("examples", [])),
                }
                continue
            current["weighted_freq"] = int(current.get("weighted_freq", 0)) + int(
                item.get("weighted_freq", 0)
            )
            current["sources"] = list(
                dict.fromkeys([*current["sources"], *item.get("sources", [])])
            )
            current["examples"] = list(
                dict.fromkeys([*current["examples"], *item.get("examples", [])])
            )[:2]
    merged = sorted(
        candidates.values(),
        key=lambda item: (-int(item.get("weighted_freq", 0)), item["lu"]),
    )
    samples.sort(
        key=lambda row: (
            -float(row.get("weight", 1.0)),
            str(row.get("source_info_id", "")),
            int(row.get("line_no", 0)),
        )
    )
    return {
        "corpus_path": corpus_path,
        "source_info_ids": [str(report.get("source_info_id", "")) for report in reports],
        "total_units": sum(int(report.get("total_units", 0)) for report in reports),
        "landed_records": sum(int(report.get("landed_records", 0)) for report in reports),
        "lu_candidates": merged[:20],
        "samples": samples[:12],
        "files": [
            {
                key: value
                for key, value in report.items()
                if key not in ("samples", "lu_candidates")
            }
            for report in reports
        ],
    }
