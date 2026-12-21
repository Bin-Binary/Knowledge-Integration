"""定位符确定性展开：把目录型 FILE 定位符展开为逐文件 URI，避免批量任务落进 LLM 上下文。"""
from __future__ import annotations

from pathlib import Path
from typing import List

from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import resolve_local_uri_path
from infra.exceptions import KnowledgePipelineError

TEXT_SUFFIXES = (
    ".md", ".markdown", ".txt", ".text", ".rst", ".adoc", ".log", ".out",
    ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".csv", ".xml",
    ".html", ".htm", ".py", ".java", ".go", ".rs", ".ts", ".js", ".sh", ".sql",
)
BINARY_SUFFIXES = (
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".zip", ".gz", ".tar", ".7z",
)
PLAIN_NAME_FILES = ("dockerfile", "makefile", "jenkinsfile", "vagrantfile", "procfile")


def _iter_files(target: Path, suffixes: tuple) -> List[Path]:
    """递归收集指定后缀或常见无后缀文本文件，跳过隐藏目录，结果按路径排序保证确定性"""
    results: List[Path] = []
    for path in target.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in suffixes and path.name.lower() not in PLAIN_NAME_FILES:
            continue
        if any(part.startswith(".") for part in path.relative_to(target).parts):
            continue
        results.append(path)
    return sorted(results)


def _to_file_uri(path: Path, root: Path) -> SourceURI:
    """以工作区相对路径作为 location，保证 info_id 跨机器稳定可溯源"""
    try:
        location = path.resolve().relative_to(root).as_posix()
    except ValueError:
        location = path.resolve().as_posix()
    return SourceURI(scheme=SourceScheme.FILE, location=location)


def expand_locator(uri: SourceURI, workspace_root: str | Path = ".") -> List[SourceURI]:
    """单文件原样返回；目录递归展开为逐文件 URI；纯扫描件目录给出显式阻断原因"""
    if uri.scheme is not SourceScheme.FILE:
        return [uri]
    target = resolve_local_uri_path(uri, workspace_root=workspace_root)
    if not target.is_dir():
        return [uri]
    files = _iter_files(target, TEXT_SUFFIXES)
    if files:
        root = Path(workspace_root).resolve()
        return [_to_file_uri(path, root) for path in files]
    hint = (
        "目录内仅含扫描件或二进制文件（PDF 扫描版无文字层），请先 OCR 转为纯文本后使用直通投料。"
        if _iter_files(target, BINARY_SUFFIXES)
        else "目录内未找到可读文本文件。"
    )
    raise KnowledgePipelineError(
        message=f"目录展开失败：{target} 中无可用文本切片。{hint}",
        stage="acquisition",
        user_friendly_hint=hint,
        metadata={"target": str(target)},
    )