"""确定性计分（<1ms，零 LLM）与四步收敛。读写同源：写侧候选发现复用同一套计分。"""
from dataclasses import dataclass, replace

from ..config import ScoreConfig
from .normalizer import alias_hits, apply_alias, bigrams, is_cjk
from .snapshot import VaultSnapshot


@dataclass(frozen=True)
class Candidate:
    frame_name: str
    score: float
    tracks: frozenset[str] = frozenset()


def score_frames(query: str, tokens, snapshot: VaultSnapshot, score: ScoreConfig) -> list[Candidate]:
    """中英双轨并行；同一框架双轨命中时得分相加并叠加共振奖励。可见性由调用方过滤。"""
    english = _english(tokens, query, snapshot, score)
    chinese = _chinese(query, snapshot, score)
    found = []
    for name in set(english) | set(chinese):
        en, zh = english.get(name, 0.0), chinese.get(name, 0.0)
        bonus = score.bilingual_bonus if en and zh else 0.0
        found.append(Candidate(name, en + zh + bonus, frozenset(t for t, v in (("en", en), ("zh", zh)) if v)))
    return sorted(found, key=lambda c: (-c.score, c.frame_name))


def _english(tokens, query: str, snapshot: VaultSnapshot, score: ScoreConfig) -> dict[str, float]:
    scores: dict[str, float] = {}
    resolved = apply_alias([t for t in tokens if not is_cjk(t)], snapshot.alias_map)
    resolved.update(alias_hits(query, snapshot.alias_map))  # 中文别名 ➔ 英文词目，走英文轨
    for original, mapped in resolved.items():
        for stem in snapshot.lemmatizer.lemmas(mapped):  # 词形变体按精确优先级依次尝试
            hits = snapshot.lu_stems.get(stem)
            if hits:
                exact = score.exact_match if original != mapped or stem == mapped else score.lemma_match
                for _, frame_name in hits:
                    scores[frame_name] = max(scores.get(frame_name, 0.0), exact)
                break
    return scores


def _chinese(query: str, snapshot: VaultSnapshot, score: ScoreConfig) -> dict[str, float]:
    scores: dict[str, float] = {}
    cjk = "".join(t for t in query if is_cjk(t))
    grams = bigrams(cjk)
    for lu, frame_name in snapshot.zh_lus:
        if lu in cjk:
            value = score.exact_match
        elif grams and bigrams(lu) & grams:  # 双字滑窗按重叠率比例计分
            value = score.bigram_max * len(bigrams(lu) & grams) / len(bigrams(lu))
        else:
            continue
        scores[frame_name] = max(scores.get(frame_name, 0.0), value)
    return scores


def converge(candidates: list[Candidate], snapshot: VaultSnapshot, score: ScoreConfig) -> list[Candidate]:
    """绝对阈值初筛 ➔ 相对落差剪枝 ➔ 父子拓扑吞并 ➔ 硬上限截断。"""
    kept = [c for c in candidates if c.score >= score.min_score]
    if not kept:
        return []
    kept = [c for c in kept if c.score >= kept[0].score * score.margin_ratio]
    kept = _absorb(kept, snapshot, score)
    return kept[: score.max_entry_frames]


def _absorb(kept: list[Candidate], snapshot: VaultSnapshot, score: ScoreConfig) -> list[Candidate]:
    """子框架吞并同时候选的父框架：父约束经扩散带出，入口处不重复渲染。"""
    names = {c.frame_name for c in kept}
    gained = {c.frame_name: c.score for c in kept}
    removed = set()
    for child in kept:
        for parent in snapshot.inherits_from(child.frame_name) & names:
            removed.add(parent)
            gained[child.frame_name] += gained[parent] * score.parent_absorb_share
    merged = [replace(c, score=gained[c.frame_name]) for c in kept if c.frame_name not in removed]
    return sorted(merged, key=lambda c: (-c.score, c.frame_name))
