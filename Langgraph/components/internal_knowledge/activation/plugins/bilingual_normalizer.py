# /components/internal_knowledge/activation/plugins/bilingual_normalizer.py
"""默认归一化算子：驼峰/蛇形拆分 + 别名归一 + NLTK 词形还原（缺语料平滑降级）+ 中文片段/Bigram。"""
from __future__ import annotations

import json
import re
from typing import Dict, List, Set

from components.internal_knowledge.activation.models import NormalizedQuery
from components.internal_knowledge.activation.registry import (
    ActivationPluginRegistry,
    ActivationStage,
)
from components.internal_knowledge.config import (
    FrameKnowledgeConfig,
    bind_nltk_data_path,
    resolve_repo_relative_path,
)

ALIAS_MAP_FILENAME = "alias_map.json"
_ENGLISH_CHUNK_RE = re.compile(r"[A-Za-z0-9]+")
_CAMEL_SPLIT_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")
_ZH_SEGMENT_RE = re.compile(r"[\u4e00-\u9fff]+")
_BIGRAM_SIZE = 2
MIN_SUFFIX_STRIP_LENGTH = 3
STOPWORDS: Set[str] = {
    "a", "an", "the", "of", "to", "in", "on", "at", "is", "are", "be", "this",
    "that", "these", "those", "for", "and", "or", "with", "by", "it", "do", "does",
    "did", "as", "from", "so", "if", "then", "than", "but", "not", "we", "you",
}


def _regex_lemma(token: str) -> str:
    """缺 wordnet 语料时的正则词缀剥离（平滑降级，绝不抛出异常）"""
    for suffix in ("ing", "ed"):
        if token.endswith(suffix) and len(token) > len(suffix) + 2:
            return token[: -len(suffix)]
    if token.endswith("s") and not token.endswith("ss") and len(token) > MIN_SUFFIX_STRIP_LENGTH:
        return token[:-1]
    return token


def _split_identifier(chunk: str) -> List[str]:
    """把驼峰 / 蛇形英文标识拆分为原子词元（AuthMiddleware -> auth, middleware）"""
    return _CAMEL_SPLIT_RE.findall(chunk)


@ActivationPluginRegistry.register(
    ActivationStage.NORMALIZE, "bilingual_wordnet", is_default=True
)
class BilingualNormalizer:
    """双语归一化算子：英文词形还原轨道 + 中文精确片段/双字滑窗轨道"""

    def __init__(self, config: FrameKnowledgeConfig) -> None:
        self._config = config
        self._alias_map = self._load_alias_map()
        self._lemmatizer = self._build_lemmatizer()

    def _load_alias_map(self) -> Dict[str, str]:
        """从 <vault_root>/alias_map.json 加载中英别名映射（缺失时返回空表）"""
        root = resolve_repo_relative_path(self._config.storage.vault_root)
        path = root / ALIAS_MAP_FILENAME
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(payload, dict):
            return {}
        return {str(key).casefold(): str(value).casefold() for key, value in payload.items()}

    def _build_lemmatizer(self):
        """安全挂载 nltk_data 后构建 WordNetLemmatizer；缺语料时返回 None 触发降级"""
        bind_nltk_data_path(self._config.storage.nltk_data_dir)
        try:
            from nltk.stem import WordNetLemmatizer

            lemmatizer = WordNetLemmatizer()
            lemmatizer.lemmatize("tests", pos="n")
            return lemmatizer
        except (ImportError, LookupError, OSError):
            return None

    def _lemmatize(self, token: str) -> str:
        """按 v / n 双重还原；无 lemmatizer 时回退正则词缀剥离"""
        if self._lemmatizer is None:
            return _regex_lemma(token)
        verb = self._lemmatizer.lemmatize(token, pos="v")
        noun = self._lemmatizer.lemmatize(token, pos="n")
        for candidate in (verb, noun):
            if candidate != token:
                return candidate
        return token

    def _extract_en_tokens(self, query: str) -> List[str]:
        """英文轨道：拆分标识 + 停用词过滤 + 别名归一 + 词形还原"""
        tokens: List[str] = []
        for chunk in _ENGLISH_CHUNK_RE.findall(query):
            for raw in _split_identifier(chunk):
                lowered = raw.casefold()
                if lowered in STOPWORDS:
                    continue
                lemma = self._lemmatize(self._alias_map.get(lowered, lowered))
                if lemma and lemma not in tokens:
                    tokens.append(lemma)
        return tokens

    def _extract_zh_segments(self, query: str) -> List[str]:
        """中文轨道：提取连续中文字符片段"""
        return [segment for segment in _ZH_SEGMENT_RE.findall(query) if segment]

    def _build_bigrams(self, segments: List[str]) -> Set[str]:
        """中文双字滑窗集合"""
        bigrams: Set[str] = set()
        for segment in segments:
            for index in range(len(segment) - _BIGRAM_SIZE + 1):
                bigrams.add(segment[index : index + _BIGRAM_SIZE])
        return bigrams

    def normalize(self, query: str) -> NormalizedQuery:
        """归一化入口：并行产出英文词元、中文片段与双字滑窗，并做别名归一"""
        segments = self._extract_zh_segments(query)
        tokens = self._extract_en_tokens(query)
        for segment in segments:
            mapped = self._alias_map.get(segment)
            if mapped and mapped not in tokens:
                tokens.append(mapped)
        return NormalizedQuery(
            raw_query=query,
            en_tokens=tokens,
            zh_segments=segments,
            zh_bigrams=self._build_bigrams(segments),
        )