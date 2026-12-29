from typing import Dict, List, Optional, Set, Tuple
from trigger_extractor.domain.models import (
    CharSpan,
    Token,
    MWEEntry,
    CandidateUnit,
)
from trigger_extractor.domain.protocols import LexiconUpdater, MWEJudge, LexiconProvider


class HybridMWEMerger:
    # 封闭语法功能词直接内置默认值，无需外部配置
    DEFAULT_LIGHT_VERBS = {"进行", "加以", "予以", "做出", "作出", "展开", "实施"}
    DEFAULT_RESULT_COMPLEMENTS = {"出", "出来", "完", "掉", "住", "成", "好", "到", "起", "起来", "开", "下去"}

    def __init__(
        self,
        lexicon_provider: LexiconProvider,
        ai_judge: Optional[MWEJudge] = None,
        lexicon_updater: Optional[LexiconUpdater] = None,
        light_verbs: Optional[Set[str]] = None,
        result_complements: Optional[Set[str]] = None,
    ):
        self._provider = lexicon_provider
        self._ai_judge = ai_judge
        self._updater = lexicon_updater
        self._light_verbs = light_verbs or self.DEFAULT_LIGHT_VERBS
        self._result_complements = result_complements or self.DEFAULT_RESULT_COMPLEMENTS

    async def merge(self, sentence: str, tokens: List[Token]) -> List[CandidateUnit]:
        if not tokens:
            return []

        known_mwes = self._provider.get_known_mwes()
        max_n = max((len(k) for k, v in known_mwes.items() if v.is_contiguous), default=1)

        merged_groups: List[Tuple[Tuple[int, ...], str, str]] = []
        consumed: Set[int] = set()
        n = len(tokens)

        # ---------------------------------------------------------
        # 阶段 A: 连续 MWE 扫描（L1 词表直推 + L2 动补规则 + L3 AI 兜底）
        # ---------------------------------------------------------
        i = 0
        while i < n:
            if i in consumed:
                i += 1
                continue

            matched_l1 = self._match_contiguous_lexicon(tokens, i, known_mwes, max_n)
            if matched_l1 is not None:
                indices, entry = matched_l1
                surface = "".join(tokens[idx].text for idx in indices)
                merged_groups.append((indices, surface, entry.pos))
                consumed.update(indices)
                i = indices[-1] + 1
                continue

            if self._is_contiguous_verb_complement(tokens, i):
                indices = (i, i + 1)
                surface = f"{tokens[i].text}{tokens[i + 1].text}"
                merged_groups.append((indices, surface, tokens[i].pos))
                consumed.update(indices)
                i += 2
                continue

            if self._is_ambiguous_contiguous_pair(tokens, i) and self._ai_judge is not None:
                indices = (i, i + 1)
                surface = f"{tokens[i].text}{tokens[i + 1].text}"
                is_mwe, merged_pos = await self._ai_judge.judge_mwe(
                    sentence=sentence,
                    tokens=tokens,
                    candidate_indices=indices,
                    relation_hint="ambiguous_verb_complement_or_compound",
                )
                if is_mwe:
                    merged_groups.append((indices, surface, merged_pos))
                    consumed.update(indices)
                    self._notify_lexicon_update(surface, merged_pos, True, sentence)
                    i += 2
                    continue

            i += 1

        # ---------------------------------------------------------
        # 阶段 B: 非连续 MWE 扫描（如 "进行了一次快速旋转" -> "进行...旋转"）
        # ---------------------------------------------------------
        for idx, tok in enumerate(tokens):
            if idx in consumed:
                continue

            if tok.pos == "VERB" and tok.text in self._light_verbs:
                obj_idx = self._find_direct_object(tokens, idx, consumed)
                if obj_idx is not None:
                    pair = tuple(sorted((idx, obj_idx)))
                    pattern_key = f"{tokens[pair[0]].text}+{tokens[pair[1]].text}"
                    surface_form = f"{tokens[pair[0]].text}...{tokens[pair[1]].text}"

                    if pattern_key in known_mwes:
                        entry = known_mwes[pattern_key]
                        merged_groups.append((pair, surface_form, entry.pos))
                        consumed.update(pair)
                        continue

                    if self._ai_judge is not None:
                        is_mwe, merged_pos = await self._ai_judge.judge_mwe(
                            sentence=sentence,
                            tokens=tokens,
                            candidate_indices=pair,
                            relation_hint="light_verb_construction",
                        )
                        if is_mwe:
                            merged_groups.append((pair, surface_form, merged_pos))
                            consumed.update(pair)
                            self._notify_lexicon_update(pattern_key, merged_pos, False, sentence)

        # ---------------------------------------------------------
        # 阶段 C: 组装最终粗候选列表（未合并的孤立 Token 保持原样输出）
        # ---------------------------------------------------------
        candidates: List[CandidateUnit] = []

        for indices, surface_form, pos in merged_groups:
            spans = self._build_merged_spans(tokens, indices)
            candidates.append(
                CandidateUnit(
                    surface_form=surface_form,
                    spans=spans,
                    pos=pos,
                    is_mwe=True,
                    token_indices=indices,
                )
            )

        for idx, tok in enumerate(tokens):
            if idx not in consumed:
                candidates.append(
                    CandidateUnit(
                        surface_form=tok.text,
                        spans=(tok.span,),
                        pos=tok.pos,
                        is_mwe=False,
                        token_indices=(idx,),
                    )
                )

        candidates.sort(key=lambda c: c.spans[0].start)
        return candidates

    def _match_contiguous_lexicon(
        self,
        tokens: List[Token],
        start_idx: int,
        known_mwes: Dict[str, MWEEntry],
        max_n: int,
    ) -> Optional[Tuple[Tuple[int, ...], MWEEntry]]:
        """贪婪匹配连续词表（从最长窗口向下试探）"""
        max_end = min(len(tokens), start_idx + max_n)
        for end_idx in range(max_end, start_idx + 1, -1):
            window_indices = tuple(range(start_idx, end_idx))
            if not self._are_physically_adjacent(tokens, window_indices):
                continue
            surface = "".join(tokens[k].text for k in window_indices)
            entry = known_mwes.get(surface)
            if entry and entry.is_contiguous:
                return window_indices, entry
        return None

    def _is_contiguous_verb_complement(self, tokens: List[Token], idx: int) -> bool:
        """判定连续动补结构：如 '勾勒'(VERB) + '出'(compound:vc)"""
        if idx + 1 >= len(tokens):
            return False
        curr_tok, next_tok = tokens[idx], tokens[idx + 1]
        if curr_tok.span.end != next_tok.span.start:
            return False
        return (
            curr_tok.pos == "VERB"
            and next_tok.head_index == curr_tok.index
            and next_tok.dep_rel == "compound:vc"
            and next_tok.text in self._result_complements
        )

    def _is_ambiguous_contiguous_pair(self, tokens: List[Token], idx: int) -> bool:
        """探测需要交由 AI 判定的连续模糊搭配"""
        if idx + 1 >= len(tokens):
            return False
        curr_tok, next_tok = tokens[idx], tokens[idx + 1]
        if curr_tok.span.end != next_tok.span.start:
            return False
        return next_tok.text in self._result_complements and curr_tok.pos in {"VERB", "NOUN", "ADJ"}

    @staticmethod
    def _find_direct_object(
        tokens: List[Token], verb_idx: int, consumed: Set[int]
    ) -> Optional[int]:
        """在句法依存树中查找轻动词的动作宾语"""
        valid_obj_rels = {"obj", "dobj", "compound", "dep", "nmod"}
        for idx, tok in enumerate(tokens):
            if idx in consumed or idx == verb_idx:
                continue
            if tok.head_index == verb_idx and tok.dep_rel in valid_obj_rels and tok.pos in {"NOUN", "VERB"}:
                return idx
        return None

    @staticmethod
    def _are_physically_adjacent(tokens: List[Token], indices: Tuple[int, ...]) -> bool:
        for k in range(len(indices) - 1):
            if tokens[indices[k]].span.end != tokens[indices[k + 1]].span.start:
                return False
        return True

    @staticmethod
    def _build_merged_spans(tokens: List[Token], indices: Tuple[int, ...]) -> Tuple[CharSpan, ...]:
        spans: List[CharSpan] = []
        for idx in indices:
            cur = tokens[idx].span
            if spans and spans[-1].end == cur.start:
                spans[-1] = CharSpan(spans[-1].start, cur.end)
            else:
                spans.append(cur)
        return tuple(spans)

    def _notify_lexicon_update(
        self, pattern_key: str, pos: str, is_contiguous: bool, sentence: str
    ) -> None:
        if self._updater is not None:
            self._updater.enqueue_update(
                lexicon_type="MWE",
                entry_key=pattern_key,
                metadata={"pos": pos, "is_contiguous": is_contiguous},
                context_sentence=sentence,
            )
