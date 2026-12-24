"""技术文档与排障手册蒸馏算子：剥离代码块噪音，按标题与因果位置赋权。"""
from __future__ import annotations

import re
from typing import Any, List, Optional, Tuple

from .filters import is_natural_language_dense, passes_syntactic_gatekeeper
from .models import DistilledUnit

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_EMPHASIS_RE = re.compile(r"\*\*|`")
_SENTENCE_SPLIT_RE = re.compile(r"[。；;!！?？\n]+|(?<=[a-zA-Z0-9])\.\s+")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)")
_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
_LIST_PREFIX_RE = re.compile(r"^[>*\-\d.]+\s*")
_TABLE_SEPARATOR_RE = re.compile(r"^\|?[\s:|-]+$")
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_PAREN_ONLY_RE = re.compile(r"^[（(][^）)]*[）)]$")
_CAUSAL_CUES = (
    "失败", "错误", "异常", "导致", "必须", "禁止", "超时", "不匹配", "否则",
    "fail", "error", "mismatch", "cannot", "unable", "timeout", "must",
)


def _line_offsets(raw_text: str) -> List[Tuple[str, int]]:
    """按 \\n 切行并返回 (行内容, 行首字符偏移)，保证 span 与原文逐字对齐"""
    rows: List[Tuple[str, int]] = []
    offset = 0
    for raw_line in raw_text.split("\n"):
        body = raw_line.rstrip("\r")
        rows.append((body, offset))
        offset += len(raw_line) + 1
    return rows


def _table_cells(line: str) -> List[str]:
    """把 Markdown 表格行拆为单元格文本（<br> 视为句间分隔，* 视为斜体标记）"""
    body = line.strip().strip("|")
    cells: List[str] = []
    for raw_cell in body.split("|"):
        cell = _BR_TAG_RE.sub("；", raw_cell).replace("*", "").strip()
        if not cell or _PAREN_ONLY_RE.match(cell):
            continue
        cells.append(cell)
    return cells


def distill_markdown_doc(raw_text: str, nlp: Any, *, info_id: str = "") -> List[DistilledUnit]:
    """蒸馏 Markdown / 纯文本文档 -> 按标题(50)/告警(25)/因果句(15)/普通句(4)赋权

    逐行遍历原始文本（保留真实行号），围栏代码块（``` / ~~~）整段跳过；
    表格行按单元格拆解后逐句蒸馏（表格是参数矩阵/映射关系的主要载体，不可整体丢弃）；
    span 记录该行在原文中的字符区间，text 是剥离 Markdown 标记后的规范化切片。
    """
    raw_text = raw_text or ""
    units: List[DistilledUnit] = []
    in_fence = False
    last_table_row_start: Optional[int] = None

    def _emit(segment: str, span: Tuple[int, int], line_no: int, is_callout: bool) -> None:
        for sent in _SENTENCE_SPLIT_RE.split(segment):
            sent = sent.strip()
            if len(sent) < 6 or not is_natural_language_dense(sent):
                continue
            if _PAREN_ONLY_RE.match(sent):
                continue
            if not passes_syntactic_gatekeeper(nlp, sent):
                continue

            lower_sent = sent.lower()
            if is_callout:
                weight = 25.0
            elif any(cue in lower_sent for cue in _CAUSAL_CUES):
                weight = 15.0
            else:
                weight = 4.0

            units.append(
                DistilledUnit(
                    text=sent,
                    weight=weight,
                    source_kind="doc",
                    info_id=info_id,
                    line_no=line_no,
                    span=span,
                )
            )

    for line_no, (raw_line, line_offset) in enumerate(_line_offsets(raw_text), start=1):
        if _FENCE_RE.match(raw_line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        line = _MD_LINK_RE.sub(r"\1", raw_line).strip()
        if not line or set(line) <= {"-", "=", "*", "#"}:
            continue

        span = (line_offset, line_offset + len(raw_line))

        heading_match = _HEADING_RE.match(line)
        if heading_match:
            title = _MD_EMPHASIS_RE.sub("", heading_match.group(2)).strip()
            if len(title) >= 2:
                units.append(
                    DistilledUnit(
                        text=title,
                        weight=50.0,
                        source_kind="doc",
                        info_id=info_id,
                        line_no=line_no,
                        span=span,
                    )
                )
            continue

        if line.startswith("|"):
            if _TABLE_SEPARATOR_RE.match(line):
                if last_table_row_start is not None:
                    del units[last_table_row_start:]
                    last_table_row_start = None
                continue
            last_table_row_start = len(units)
            for cell in _table_cells(line):
                _emit(cell, span, line_no, is_callout=False)
            continue
        last_table_row_start = None

        is_callout = line.startswith(">") or any(
            k in line.lower() for k in ("note:", "warning:", "注意：", "警告：")
        )
        _emit(_MD_EMPHASIS_RE.sub("", _LIST_PREFIX_RE.sub("", line)).strip(), span, line_no, is_callout)

    return units