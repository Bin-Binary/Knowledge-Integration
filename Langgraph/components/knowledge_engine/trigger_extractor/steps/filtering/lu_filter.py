from typing import Dict, List, Optional, Set, Tuple
from trigger_extractor.domain.models import Token, CandidateUnit, TargetLU
from trigger_extractor.domain.protocols import (
    LexiconProvider,
    LexiconUpdater,
    LUJudge,
    UnknownLUQuery,
    LUJudgeDecision,
)


class HybridLUFilter:
    """
    混合激活词过滤器（异步协议适配版）
    """
    _ALLOWED_POS = {"VERB", "NOUN", "ADJ", "ADV"}

    def __init__(
        self,
        lexicon_provider: LexiconProvider,
        ai_judge: Optional[LUJudge] = None,
        lexicon_updater: Optional[LexiconUpdater] = None,
    ):
        self._provider = lexicon_provider
        self._ai_judge = ai_judge
        self._updater = lexicon_updater

        self._session_active_cache: Dict[Tuple[str, str], str] = {}
        self._session_ignored_cache: Set[Tuple[str, str]] = set()

    # [改动 1] 增加 async / await
    async def filter_targets(
        self,
        sentence: str,
        tokens: List[Token],
        candidates: List[CandidateUnit],
    ) -> List[TargetLU]:
        """单句原子过滤接口（内部直接复用批处理引擎）"""
        return (await self.filter_targets_batch([(sentence, tokens, candidates)]))[0]

    # [改动 2] 增加 async
    async def filter_targets_batch(
        self,
        batch_inputs: List[Tuple[str, List[Token], List[CandidateUnit]]],
    ) -> List[List[TargetLU]]:
        if not batch_inputs:
            return []

        active_lexicon = {**self._provider.get_active_lus(), **self._session_active_cache}

        dedup_queries: Dict[Tuple[str, str], UnknownLUQuery] = {}
        for sentence, tokens, candidates in batch_inputs:
            for cand in candidates:
                if cand.pos not in self._ALLOWED_POS:
                    continue
                lu_key = (cand.surface_form, cand.pos)
                if (
                    lu_key not in active_lexicon
                    and lu_key not in self._session_ignored_cache
                    and lu_key not in dedup_queries
                ):
                    head_tok = tokens[cand.token_indices[0]]
                    dedup_queries[lu_key] = UnknownLUQuery(
                        query_key=lu_key,
                        surface_form=cand.surface_form,
                        pos=cand.pos,
                        context_sentence=sentence,
                        dep_rel=head_tok.dep_rel,
                    )

        # [改动 3] 异步 await 调用批量 AI 判别器
        if dedup_queries and self._ai_judge is not None:
            decisions = await self._ai_judge.judge_batch(list(dedup_queries.values()))
            self._apply_ai_decisions(dedup_queries, decisions)
            active_lexicon.update(self._session_active_cache)

        results: List[List[TargetLU]] = []
        for _, _, candidates in batch_inputs:
            sentence_targets: List[TargetLU] = []
            for cand in candidates:
                if cand.pos not in self._ALLOWED_POS:
                    continue
                lu_key = (cand.surface_form, cand.pos)
                canonical_lu = active_lexicon.get(lu_key)
                if canonical_lu is not None:
                    sentence_targets.append(
                        TargetLU(
                            canonical_lu=canonical_lu,
                            surface_form=cand.surface_form,
                            spans=cand.spans,
                            pos=cand.pos,
                            is_mwe=cand.is_mwe,
                        )
                    )
            results.append(sentence_targets)

        return results

    def _apply_ai_decisions(
        self,
        queries: Dict[Tuple[str, str], UnknownLUQuery],
        decisions: Dict[Tuple[str, str], LUJudgeDecision],
    ) -> None:
        for lu_key, decision in decisions.items():
            query = queries.get(lu_key)
            if not query:
                continue

            if decision.is_evoking_frame and decision.canonical_lu:
                self._session_active_cache[lu_key] = decision.canonical_lu
                if self._updater is not None:
                    self._updater.enqueue_update(
                        lexicon_type="LU",
                        entry_key=decision.canonical_lu,
                        metadata={
                            "surface_form": query.surface_form,
                            "pos": query.pos,
                            "category": decision.category,
                        },
                        context_sentence=query.context_sentence,
                    )
            else:
                self._session_ignored_cache.add(lu_key)
