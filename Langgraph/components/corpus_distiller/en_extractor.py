"""英文候选词元提取器（支持中英混合句隔离保护，基于 spaCy 依存句法）。"""
from __future__ import annotations

import re
from typing import Any, List, Tuple

STOP_LEMMAS = {
    "be", "have", "do", "entity", "use", "get", "set", "make", "go",
    "see", "try", "let", "need", "want", "seem", "become", "show", "give",
    "raise", "error", "exception",
}

_PLACEHOLDER_RE = re.compile(r"<[A-Z_*]+>")
# 将混合句中的连续中文块临时替换为中性实体词 "entity"，防止干扰英文句法树
_CJK_BLOCK_RE = re.compile(r"[\u4e00-\u9fa5]+")


def extract_en_lus(nlp: Any, text: str) -> List[Tuple[str, str]]:
    """从纯英文或中英混合句中提取英文 MWE、核心动词、事件名词与状态形容词"""
    if not re.search(r"[a-zA-Z]{2,}", text):
        return []

    # 混合语义保护：占位符与中文块统一遮罩为 "entity"
    probe = _PLACEHOLDER_RE.sub("entity", text)
    probe = _CJK_BLOCK_RE.sub(" entity ", probe)
    probe = re.sub(r"\s+", " ", probe).strip()

    doc = nlp(probe)
    candidates: List[Tuple[str, str]] = []
    consumed_indices = set()

    # 1. 多词短语 (MWE)：短语动词 & 固定动宾搭配
    for token in doc:
        if token.text.lower() == "entity":
            continue
        if token.pos_ == "VERB":
            prt_children = [c for c in token.children if c.dep_ == "prt"]
            if prt_children:
                prt = prt_children[0]
                candidates.append((f"{token.lemma_.lower()} {prt.lemma_.lower()}.v", "MWE_PhrasalVerb"))
                consumed_indices.update({token.i, prt.i})
                continue

            dobj_children = [
                c for c in token.children
                if c.dep_ == "dobj" and c.pos_ == "NOUN" and c.text.lower() != "entity"
            ]
            if dobj_children and token.lemma_.lower() in {"throw", "obtain", "release", "pass", "fail", "trigger"}:
                obj = dobj_children[0]
                if len(obj.lemma_) >= 3:
                    candidates.append((f"{token.lemma_.lower()} {obj.lemma_.lower()}.v", "MWE_VerbObj"))
                    consumed_indices.update({token.i, obj.i})

    # 2. 单词核心动词、事件名词、状态形容词
    for token in doc:
        if token.i in consumed_indices or token.text.lower() == "entity":
            continue
        lemma = token.lemma_.lower().strip()
        if not re.fullmatch(r"[a-z]{3,}", lemma) or lemma in STOP_LEMMAS:
            continue

        if token.pos_ == "VERB" and token.dep_ in {"ROOT", "xcomp", "ccomp", "advcl", "acl", "conj"}:
            candidates.append((f"{lemma}.v", "Core_Verb"))
        elif token.pos_ == "NOUN" and token.dep_ in {"ROOT", "nsubj", "nsubjpass", "dobj", "pobj"}:
            if lemma.endswith(("tion", "ment", "ure", "ance", "ence", "ing", "or", "lock", "status", "timeout", "mismatch")):
                candidates.append((f"{lemma}.n", "Event_Noun"))
        elif token.pos_ == "ADJ" and token.dep_ in {"acomp", "ROOT", "oprd"}:
            candidates.append((f"{lemma}.a", "State_Adj"))

    return candidates
