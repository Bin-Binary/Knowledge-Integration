"""多源异构语料统一分发器（封装单例 spaCy 模型，按文件后缀分发至独立算子）。"""
from __future__ import annotations

from typing import Any, List, Optional

import spacy

from .code_distiller import distill_code_events
from .config_distiller import distill_structured_config
from .doc_distiller import distill_markdown_doc
from .log_distiller import distill_log_lines
from .models import DistilledUnit


class MultiSourceCorpusDistiller:
    """多源语料统一蒸馏入口（线程安全无状态分发）"""

    def __init__(self, nlp: Optional[Any] = None, spacy_model: str = "en_core_web_sm") -> None:
        self._nlp = nlp or spacy.load(spacy_model, disable=["ner"])

    @property
    def nlp(self) -> Any:
        return self._nlp

    def distill_text(
        self,
        raw_text: str,
        *,
        suffix: str = ".log",
        min_log_freq: int = 1,
    ) -> List[DistilledUnit]:
        ext = suffix.lower()
        if ext in {".log", ".out"}:
            return distill_log_lines(raw_text.splitlines(), self._nlp, min_freq=min_log_freq)
        if ext in {".md", ".markdown", ".rst", ".txt", ".text"}:
            return distill_markdown_doc(raw_text, self._nlp)
        if ext in {".py", ".sh"}:
            return distill_code_events(raw_code=raw_text, suffix=ext)
        if ext == ".json":
            return distill_structured_config(raw_text)
        return distill_markdown_doc(raw_text, self._nlp)
