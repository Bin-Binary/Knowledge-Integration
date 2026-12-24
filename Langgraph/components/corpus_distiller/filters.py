"""共享语言学密度过滤与 FrameNet 句法门控原语。"""
from __future__ import annotations

import re
from typing import Any

_CLI_HELP_RE = re.compile(r"(?:^|\s)--?[a-zA-Z0-9_-]+(?:=\S+)?\s{3,}[a-zA-Z]")
_VAR_ASSIGN_RE = re.compile(r"^(?:export\s+|local\s+)?[a-zA-Z_][a-zA-Z0-9_]*=")
_PLACEHOLDER_RE = re.compile(r"<[A-Z_*]+>")
_WORD_TOKEN_RE = re.compile(r"[a-zA-Z]{2,}|[\u4e00-\u9fa5]{2,}")
_CJK_TERM_RE = re.compile(r"[\u4e00-\u9fa5]{2,}")


def is_natural_language_dense(text: str) -> bool:
    """统计语言学密度过滤（排除代码片段、编译参数、CLI 帮助文档与变量赋值）"""
    if _CLI_HELP_RE.search(text) or _VAR_ASSIGN_RE.match(text):
        return False

    skeleton = _PLACEHOLDER_RE.sub(" ", text).strip()
    if len(skeleton) < 4:
        return False

    if _CJK_TERM_RE.search(skeleton):
        return True

    alpha_chars = sum(c.isalpha() for c in skeleton)
    symbol_chars = sum(not c.isalnum() and not c.isspace() for c in skeleton)
    total_non_space = alpha_chars + symbol_chars + sum(c.isdigit() for c in skeleton)

    if total_non_space == 0 or (alpha_chars / total_non_space) < 0.55:
        return False
    if (symbol_chars / total_non_space) > 0.25:
        return False

    tokens = skeleton.split()
    if any(len(t) > 28 for t in tokens):
        return False
    return len([t for t in tokens if _WORD_TOKEN_RE.search(t)]) >= 2


def passes_syntactic_gatekeeper(nlp: Any, text: str) -> bool:
    """FrameNet 句法门控（验证是否具备事件谓词或核心事件名词结构）"""
    if _CJK_TERM_RE.search(text):
        return True

    probe = _PLACEHOLDER_RE.sub("entity", text)
    doc = nlp(probe)

    for token in doc:
        if token.text.lower() == "entity":
            continue
        if token.pos_ == "VERB" and len(token.lemma_) >= 2:
            return True
        if token.pos_ == "NOUN" and token.dep_ in {"ROOT", "nsubj", "dobj", "pobj"} and len(token.lemma_) >= 3:
            return True
    return False
