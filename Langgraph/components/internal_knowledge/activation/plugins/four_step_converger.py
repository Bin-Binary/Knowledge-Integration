# /components/internal_knowledge/activation/plugins/four_step_converger.py
"""默认收敛算子：双轨并行计分 + 四步收敛裁决（阈值初筛/相对剪枝/拓扑吞并/硬截断）。"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional, Set

from components.internal_knowledge.activation.models import (
    NormalizedQuery, ScoredFrameEntry, TRACK_EN, TRACK_VECTOR, TRACK_ZH,
)
from components.internal_knowledge.activation.registry import (
    ActivationPluginRegistry, ActivationStage,
)
from components.internal_knowledge.config import (
    FrameKnowledgeConfig, resolve_repo_relative_path,
)
from components.internal_knowledge.schemas.frame import FrameDefinition, FrameRelationType

INHERITANCE_VALUE = FrameRelationType.INHERITANCE.value
ALIAS_MAP_FILENAME = "alias_map.json"
_ZH_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_LU_SUFFIX_RE = re.compile(r"\.(v|n|a|adv|adj|prep)$", re.IGNORECASE)
_BIGRAM_SIZE = 2


def _strip_lu_suffix(lex_unit: str) -> str:
    """剥离 lex unit 的词性后缀（refactor.v -> refactor）"""
    return _LU_SUFFIX_RE.sub("", lex_unit).strip()


def _cosine(left: List[float], right: List[float]) -> float:
    """余弦相似度（任一向量为空或长度不一致时返回 0）"""
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm else 0.0


@ActivationPluginRegistry.register(
    ActivationStage.CONVERGE, "four_step_convergence", is_default=True
)
class FourStepConverger:
    """双轨计分与四步收敛算子（所有权重与阈值均来自 config，零硬编码）"""

    def __init__(
        self, config: FrameKnowledgeConfig, storage: Any, embedding_client: Optional[Any] = None
    ) -> None:
        self._config = config
        self._storage = storage
        self._embedding_client = embedding_client
        self._scores = config.activation.scores
        self._thresholds = config.activation.thresholds
        self._alias_values = self._load_alias_values()

    def _load_alias_values(self) -> Set[str]:
        """加载别名映射的目标词集合（用于区分 exact_match 与 lemma_match）"""
        path = resolve_repo_relative_path(self._config.storage.vault_root) / ALIAS_MAP_FILENAME
        if not path.is_file():
            return set()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        return {str(value).casefold() for value in payload.values()} if isinstance(payload, dict) else set()

    def _admitted_frames(self, include_draft: bool) -> List[FrameDefinition]:
        """仅保留可被激活词唤醒且状态准入的框架"""
        return [
            frame for frame in self._storage.snapshot.frames_by_name.values()
            if frame.is_lexical and (include_draft or frame.status == "verified")
        ]

    def _en_score(self, frame: FrameDefinition, query: NormalizedQuery) -> float:
        """英文轨道：还原词精确命中记 lemma_match，别名映射命中记 exact_match"""
        index = {_strip_lu_suffix(lu).casefold() for lu in frame.lex_units}
        best = 0.0
        for token in query.en_tokens:
            if token not in index:
                continue
            hit = self._scores.exact_match if token in self._alias_values else self._scores.lemma_match
            best = max(best, hit)
        return best

    def _zh_score(self, frame: FrameDefinition, query: NormalizedQuery) -> float:
        """中文轨道：精确子串命中记 exact_match，否则按 Bigram 重叠率记 bigram_max"""
        units = [_strip_lu_suffix(lu) for lu in frame.lex_units if _ZH_CHAR_RE.search(lu)]
        if not units:
            return 0.0
        for segment in query.zh_segments:
            if any(unit and (unit in segment or segment in unit) for unit in units):
                return self._scores.exact_match
        if not query.zh_bigrams:
            return 0.0
        unit_bigrams = {u[i : i + _BIGRAM_SIZE] for u in units for i in range(len(u) - _BIGRAM_SIZE + 1)}
        overlap = len(query.zh_bigrams & unit_bigrams) / len(query.zh_bigrams)
        return self._scores.bigram_max * overlap if overlap > 0 else 0.0

    def _score_frame(
        self, frame: FrameDefinition, query: NormalizedQuery
    ) -> Optional[ScoredFrameEntry]:
        """单框架双轨合成计分：两轨同时命中叠加 bilingual_bonus"""
        en_score = self._en_score(frame, query)
        zh_score = self._zh_score(frame, query)
        if en_score == 0.0 and zh_score == 0.0:
            return None
        tracks = [TRACK_EN] if en_score > 0.0 else []
        if zh_score > 0.0:
            tracks.append(TRACK_ZH)
        total = en_score + zh_score
        if en_score > 0.0 and zh_score > 0.0:
            total += self._scores.bilingual_bonus
        return ScoredFrameEntry(frame_name=frame.frame_name, score=total, matched_tracks=tracks)

    def _score_all(self, query: NormalizedQuery, include_draft: bool) -> Dict[str, ScoredFrameEntry]:
        """对所有准入框架执行双轨计分"""
        scored: Dict[str, ScoredFrameEntry] = {}
        for frame in self._admitted_frames(include_draft):
            entry = self._score_frame(frame, query)
            if entry is not None:
                scored[frame.frame_name] = entry
        return scored

    def _embed(self, text: str) -> List[float]:
        """调用可选向量客户端（支持 embed / embed_text / encode）"""
        for attr in ("embed", "embed_text", "encode"):
            fn = getattr(self._embedding_client, attr, None)
            if callable(fn):
                try:
                    return list(fn(text))
                except Exception:
                    return []
        return []

    def _vector_fallback(
        self, query: NormalizedQuery, include_draft: bool, top_k: int
    ) -> Dict[str, ScoredFrameEntry]:
        """确定性门控全失时的向量兜底：余弦相似度 >= vector_min_similarity 的 Top-K"""
        if self._embedding_client is None:
            return {}
        query_vec = self._embed(query.raw_query)
        if not query_vec:
            return {}
        candidates: List[ScoredFrameEntry] = []
        for frame in self._admitted_frames(include_draft):
            text = f"{frame.frame_name} {frame.definition} {' '.join(frame.lex_units)}"
            similarity = _cosine(query_vec, self._embed(text))
            if similarity >= self._thresholds.vector_min_similarity:
                candidates.append(ScoredFrameEntry(
                    frame_name=frame.frame_name, score=similarity, matched_tracks=[TRACK_VECTOR]))
        candidates.sort(key=lambda entry: entry.score, reverse=True)
        return {entry.frame_name: entry for entry in candidates[:top_k]}

    def _absorb_parents(self, entries: Dict[str, ScoredFrameEntry]) -> Dict[str, ScoredFrameEntry]:
        """第 3 步：拓扑吞并，Child --[Inherits from]--> Parent 时移除父框并折半累加"""
        result = dict(entries)
        removed: Set[str] = set()
        for child_name, child in list(entries.items()):
            for relation, parent in self._storage.snapshot.out_edges.get(child_name, ()):
                if relation != INHERITANCE_VALUE or parent not in entries or parent in removed:
                    continue
                merged = child.score + result[parent].score * self._scores.parent_absorb_ratio
                result[child_name] = ScoredFrameEntry(
                    frame_name=child.frame_name, score=merged, matched_tracks=child.matched_tracks)
                removed.add(parent)
        for name in removed:
            result.pop(name, None)
        return result

    def converge(
        self, query: NormalizedQuery, max_entry_frames: int, include_draft: bool
    ) -> List[ScoredFrameEntry]:
        """四步收敛入口：阈值初筛 -> 相对剪枝 -> 拓扑吞并 -> 硬上限截断"""
        scored = self._score_all(query, include_draft)
        min_score = self._thresholds.deterministic_min_score
        if not any(entry.score >= min_score for entry in scored.values()):
            scored.update(self._vector_fallback(query, include_draft, max_entry_frames))
        filtered = {name: entry for name, entry in scored.items() if entry.score >= min_score}
        if not filtered:
            return []
        floor = max(entry.score for entry in filtered.values()) * self._thresholds.relative_margin_ratio
        filtered = {name: entry for name, entry in filtered.items() if entry.score >= floor}
        filtered = self._absorb_parents(filtered)
        ordered = sorted(filtered.values(), key=lambda entry: entry.score, reverse=True)
        return ordered[:max_entry_frames]