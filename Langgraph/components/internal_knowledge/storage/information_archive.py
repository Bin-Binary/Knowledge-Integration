# /components/internal_knowledge/storage/information_archive.py
"""information 离散切片归档读写（YAML Frontmatter + 原文正文），供双层归档存储内核复用。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import yaml

from components.internal_knowledge.schemas.information import Information

INFORMATION_FILE_SUFFIX = ".md"
FRONTMATTER_DELIMITER = "---"
FRONTMATTER_FIELDS = ("info_id", "topic", "source")
QUERY_TERM_SPLIT_PATTERN = r"[^\w\u4e00-\u9fff]+"
MIN_QUERY_TERM_LENGTH = 1

_UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|]')
_QUERY_TERM_SPLIT_RE = re.compile(QUERY_TERM_SPLIT_PATTERN)


def safe_filename(info_id: str) -> str:
    """把主键中的文件系统非法字符替换为下划线，保证跨平台可落盘"""
    return _UNSAFE_FILENAME_RE.sub("_", info_id)


def information_path(directory: Path, info_id: str) -> Path:
    """主键 ➔ information/<safe_info_id>.md 物理路径"""
    return directory / f"{safe_filename(info_id)}{INFORMATION_FILE_SUFFIX}"


def render_information(info: Information) -> str:
    """渲染 YAML Frontmatter（info_id/topic/source）+ 原文正文"""
    payload = info.model_dump(mode="json", exclude_none=True)
    frontmatter = {key: payload[key] for key in FRONTMATTER_FIELDS if key in payload}
    header = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
    return f"{FRONTMATTER_DELIMITER}\n{header}\n{FRONTMATTER_DELIMITER}\n\n{info.information}\n"


def _split_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    if not text.startswith(FRONTMATTER_DELIMITER):
        return {}, text
    parts = text.split(FRONTMATTER_DELIMITER, 2)
    if len(parts) < 3:
        return {}, text
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), parts[2]


def parse_information(path: Path, fallback_id: str) -> Optional[Information]:
    """解析单个切片文件；文件缺失或正文为空时返回 None"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    meta, body = _split_frontmatter(text)
    content = body.strip()
    if not content:
        return None
    return Information(
        info_id=str(meta.get("info_id") or fallback_id),
        information=content,
        topic=meta.get("topic") or None,
    )


def load_informations(directory: Path, info_ids: Sequence[str]) -> List[Information]:
    """按主键批量水合原文切片（缺失项静默跳过，保持入参顺序）"""
    infos: List[Information] = []
    for info_id in info_ids:
        parsed = parse_information(information_path(directory, info_id), info_id)
        if parsed is not None:
            infos.append(parsed)
    return infos


def search_information_ids(directory: Path, query: str, top_k: int) -> List[str]:
    """原文切片关键词基线检索：按查询词元命中次数降序返回 info_id"""
    terms = [
        term
        for term in _QUERY_TERM_SPLIT_RE.split(query.casefold())
        if len(term) >= MIN_QUERY_TERM_LENGTH
    ]
    if not terms or top_k <= 0:
        return []
    scored: List[Tuple[int, str]] = []
    for path in sorted(directory.glob(f"*{INFORMATION_FILE_SUFFIX}")):
        info = parse_information(path, path.stem)
        if info is None:
            continue
        text = info.information.casefold()
        hits = sum(text.count(term) for term in terms)
        if hits > 0:
            scored.append((hits, info.info_id))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [info_id for _, info_id in scored[:top_k]]