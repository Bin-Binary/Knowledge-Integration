"""技术文档与排障手册蒸馏算子：剥离代码块噪音，按标题与因果位置赋权。"""
from __future__ import annotations

import re
from typing import Any, List

from .filters import is_natural_language_dense, passes_syntactic_gatekeeper
from .models import DistilledUnit

_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_SENTENCE_SPLIT_RE = re.compile(r"[。；;!！?？\n]+|(?<=[a-zA-Z0-9])\.\s+")
_CAUSAL_CUES = (
    "失败", "错误", "异常", "导致", "必须", "禁止", "超时", "不匹配",
    "fail", "error", "mismatch", "cannot", "unable", "timeout", "must",
)


def distill_markdown_doc(raw_text: str, nlp: Any) -> List[DistilledUnit]:
    """蒸馏 Markdown / 纯文本文档 -> 按标题(50)/告警(25)/因果句(15)/普通句(4)赋权"""
    cleaned = _CODE_FENCE_RE.sub("\n", raw_text or "")
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)

    units: List[DistilledUnit] = []
    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("|") or set(line) <= {"-", "=", "*", "#"}:
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.+)\$", line)
        if heading_match:
            title = heading_match.group(2).strip()
            if len(title) >= 2:
                units.append(DistilledUnit(text=title, weight=50, source_kind="doc"))
            continue

        is_callout = line.startswith(">") or any(
            k in line.lower() for k in ("note:", "warning:", "注意：", "警告：")
        )
        line_body = re.sub(r"^[>*\-\d.]+\s*", "", line).strip()

        for sent in _SENTENCE_SPLIT_RE.split(line_body):
            sent = sent.strip()
            if len(sent) < 6 or not is_natural_language_dense(sent):
                continue
            if not passes_syntactic_gatekeeper(nlp, sent):
                continue

            lower_sent = sent.lower()
            if is_callout:
                weight = 25
            elif any(cue in lower_sent for cue in _CAUSAL_CUES):
                weight = 15
            else:
                weight = 4

            units.append(DistilledUnit(text=sent, weight=weight, source_kind="doc"))

    return units
