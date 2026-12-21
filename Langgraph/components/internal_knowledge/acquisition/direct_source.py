# /components/internal_knowledge/acquisition/direct_source.py
"""直通采集：跳过协议解析与 I/O，把调用方已就绪的纯文本按锚点切块并直接构造 Information。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence

from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import apply_window_bounds, generate_info_id

DEFAULT_SOURCE = "direct/manual_text"
DEFAULT_CHUNK_CHARS = 1800
DEFAULT_OVERLAP_CHARS = 200
_PAGE_MARK_RE = re.compile(r"<!--\s*page[=:](\d+)\s*-->")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
_PARAGRAPH_SPLIT_RE = re.compile(r"\n\s*\n")
_ANCHOR_SAFE_RE = re.compile(r"[^0-9a-zA-Z_]+")


@dataclass(frozen=True)
class TextBlock:
    """直通文本块：锚点即溯源坐标，正文为高保真原文"""

    anchor: str
    text: str


def _slug(raw: str) -> str:
    """把任意标题规整为可寻址的锚点片段"""
    return _ANCHOR_SAFE_RE.sub("_", raw or "").strip("_").lower() or "section"


def _split_by_pages(text: str) -> List[TextBlock]:
    """按显式页标切块（扫描件 OCR 产出的标准形态），锚点保留原始页码"""
    marks = list(_PAGE_MARK_RE.finditer(text))
    if not marks:
        return []
    blocks: List[TextBlock] = []
    head = text[: marks[0].start()].strip()
    if head:
        blocks.append(TextBlock("page=0", head))
    for idx, mark in enumerate(marks):
        end = marks[idx + 1].start() if idx + 1 < len(marks) else len(text)
        body = text[mark.end():end].strip()
        if body:
            blocks.append(TextBlock(f"page={mark.group(1)}", body))
    return blocks


def _split_by_headings(text: str) -> List[TextBlock]:
    """按 Markdown 标题切块，锚点取标题 slug（比行号更抗内容变更）"""
    marks = list(_HEADING_RE.finditer(text))
    if not marks:
        return []
    blocks: List[TextBlock] = []
    head = text[: marks[0].start()].strip()
    if head:
        blocks.append(TextBlock("sec=preamble", head))
    for idx, mark in enumerate(marks):
        end = marks[idx + 1].start() if idx + 1 < len(marks) else len(text)
        body = text[mark.start():end].strip()
        if body:
            blocks.append(TextBlock(f"sec={_slug(mark.group(2))}", body))
    return blocks


def _split_by_paragraphs(text: str, chunk_chars: int) -> List[TextBlock]:
    """无页标无标题时按自然段贪心聚合，避免把语义完整的段落硬切开"""
    paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT_RE.split(text) if p.strip()]
    blocks: List[TextBlock] = []
    buffer: List[str] = []
    for paragraph in paragraphs:
        if buffer and len("\n\n".join(buffer + [paragraph])) > chunk_chars:
            blocks.append(TextBlock(f"block={len(blocks) + 1}", "\n\n".join(buffer)))
            buffer = [paragraph]
        else:
            buffer.append(paragraph)
    if buffer:
        blocks.append(TextBlock(f"block={len(blocks) + 1}", "\n\n".join(buffer)))
    return blocks


def _apply_window(
    blocks: Sequence[TextBlock], chunk_chars: int, overlap_chars: int
) -> List[TextBlock]:
    """超长块按重叠滑窗再切，防止单条切片撑爆评估与抽取模型上下文"""
    result: List[TextBlock] = []
    for block in blocks:
        pieces = apply_window_bounds(block.text, chunk_chars, overlap_chars)
        if len(pieces) <= 1:
            result.append(block)
            continue
        for seq, piece in enumerate(pieces, start=1):
            result.append(TextBlock(f"{block.anchor}-{seq}", piece))
    return result


def split_text_blocks(
    text: str,
    *,
    chunk_chars: int = DEFAULT_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> List[TextBlock]:
    """按 页标 -> 章节标题 -> 自然段 的优先级切块，锚点保持确定性可溯源"""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    blocks = (
        _split_by_pages(raw)
        or _split_by_headings(raw)
        or _split_by_paragraphs(raw, max(1, int(chunk_chars)))
    )
    return _apply_window(blocks, max(1, int(chunk_chars)), max(0, int(overlap_chars)))


def build_informations(
    blocks: Sequence[TextBlock],
    *,
    source: str = DEFAULT_SOURCE,
    topic: Optional[str] = None,
    cognizer_id: Optional[str] = None,
) -> List[Information]:
    """把文本块构造成带稳定 info_id 与 URI 锚点的 Information 集合（零 I/O）"""
    location = source or DEFAULT_SOURCE
    results: List[Information] = []
    for block in blocks:
        uri = SourceURI(scheme=SourceScheme.FILE, location=location, anchor=block.anchor)
        results.append(
            Information(
                info_id=generate_info_id(uri),
                information=block.text,
                cognizer_id=cognizer_id,
                topic=topic or None,
                source=uri,
            )
        )
    return results