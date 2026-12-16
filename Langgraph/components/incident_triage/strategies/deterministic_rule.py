"""Deterministic fingerprint and cooccurrence triage strategy."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from ..contracts import (
    ClassificationOutcome,
    RootCauseCandidate,
    RoutePath,
    TriageEnvelope,
)
from ..registry import ClassifierStrategyRegistry
from ..taxonomy import CooccurrenceRoute, FaultTaxonomyConfig

_Hit = Tuple[int, str, Dict[str, str], str]


@ClassifierStrategyRegistry.register("deterministic_rule", description="高区分度指纹 + 共现滑窗确定性分类")
class DeterministicRuleStrategy:
    strategy_id = "deterministic_rule"

    def __init__(self, taxonomy: FaultTaxonomyConfig) -> None:
        self._taxonomy = taxonomy
        self._noise = [re.compile(pattern) for pattern in taxonomy.noise_drop_patterns]
        self._strong = {
            item.problem_type: [(pattern, re.compile(pattern)) for pattern in item.patterns]
            for item in taxonomy.problem_types
        }

    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope:
        lines = envelope.raw_log.splitlines()
        hits, low_lines, error_lines = self._scan(lines)
        outcome = self._route(hits, low_lines, error_lines, lines)
        return envelope.evolve(classification=outcome).with_diagnostic("strategy", self.strategy_id)

    def _scan(self, lines: List[str]) -> Tuple[Dict[str, List[_Hit]], Dict[str, List[int]], List[str]]:
        hits: Dict[str, List[_Hit]] = {}
        low_lines: Dict[str, List[int]] = {token: [] for token in self._taxonomy.low_discriminative_pool}
        error_lines: List[str] = []
        for number, raw in enumerate(lines, 1):
            if any(noise.search(raw) for noise in self._noise):
                continue
            strong_hit = False
            for problem_type, patterns in self._strong.items():
                for pattern, compiled in patterns:
                    match = compiled.search(raw)
                    if not match:
                        continue
                    strong_hit = True
                    groups = {key: value for key, value in match.groupdict().items() if value}
                    hits.setdefault(problem_type, []).append((number, pattern, groups, raw.strip()))
            lowered = raw.lower()
            for token, positions in low_lines.items():
                if token.lower() in lowered:
                    positions.append(number)
            if not strong_hit and any(word in lowered for word in ("error", "failed", "exception")):
                error_lines.append(raw.strip())
        return hits, low_lines, error_lines

    def _route(
        self,
        hits: Dict[str, List[_Hit]],
        low_lines: Dict[str, List[int]],
        error_lines: List[str],
        lines: List[str],
    ) -> ClassificationOutcome:
        if len(hits) == 1:
            problem_type = next(iter(hits))
            candidate = self._candidate(problem_type, hits[problem_type], 0.9)
            return ClassificationOutcome(
                route_path=RoutePath.DIRECT_LOCKED,
                candidates=[candidate],
                core_fields=self._converge(problem_type, candidate.evidence_lines),
                strategy_id=self.strategy_id,
                rationale="单一高区分度大类命中",
            )
        if len(hits) >= 2:
            candidates = sorted(
                (self._candidate(problem_type, group, 0.6) for problem_type, group in hits.items()),
                key=lambda item: (item.first_seen_line, item.problem_type),
            )
            primary = candidates[0]
            return ClassificationOutcome(
                route_path=RoutePath.CASCADE_CANDIDATES,
                candidates=candidates,
                core_fields=self._converge(primary.problem_type, primary.evidence_lines),
                strategy_id=self.strategy_id,
                rationale="多类强指纹扁平收口，放弃跨类因果链",
            )
        cooccurrence = self._match_cooccurrence(low_lines, lines)
        if cooccurrence is not None:
            route, first_line, evidence = cooccurrence
            candidate = RootCauseCandidate(
                problem_type=route.problem_type,
                category=self._taxonomy.category_of(route.problem_type),
                matched_pattern="cooccurrence",
                first_seen_line=first_line,
                evidence_lines=[evidence] if evidence else [],
                confidence=0.5,
            )
            return ClassificationOutcome(
                route_path=RoutePath.COOCCURRENCE_FALLBACK,
                candidates=[candidate],
                core_fields=self._converge(route.problem_type, candidate.evidence_lines),
                strategy_id=self.strategy_id,
                rationale="弱词局部滑窗共现触发",
            )
        return ClassificationOutcome(
            route_path=RoutePath.UNKNOWN_NEEDS_AI,
            candidates=[],
            core_fields={},
            unknown_fragments=error_lines[:10],
            strategy_id=self.strategy_id,
            rationale="无强指纹且无局部共现",
        )

    def _candidate(self, problem_type: str, hits: List[_Hit], confidence: float) -> RootCauseCandidate:
        ordered = sorted(hits, key=lambda item: item[0])
        entities: Dict[str, str] = {}
        for _, _, groups, _ in ordered:
            entities.update(groups)
        evidence: List[str] = []
        for _, _, _, text in ordered:
            if text and text not in evidence:
                evidence.append(text)
        return RootCauseCandidate(
            problem_type=problem_type,
            category=self._taxonomy.category_of(problem_type),
            matched_pattern=ordered[0][1],
            first_seen_line=ordered[0][0],
            extracted_entities=entities,
            evidence_lines=evidence[:5],
            confidence=confidence,
        )

    def _converge(self, problem_type: str, evidence_lines: List[str]) -> Dict[str, str]:
        rules = [rule for rule in self._taxonomy.convergence_rules if rule.problem_type == problem_type]
        defaults = [rule for rule in rules if not rule.low_token_patterns]
        specifics = [rule for rule in rules if rule.low_token_patterns]
        merged: Dict[str, str] = dict(defaults[0].core_fields) if defaults else {}
        blob = "\n".join(evidence_lines).lower()
        best = None
        for rule in specifics:
            if all(token.lower() in blob for token in rule.low_token_patterns):
                if best is None or len(rule.low_token_patterns) > len(best.low_token_patterns):
                    best = rule
        if best is not None:
            merged.update(best.core_fields)
        return merged

    def _match_cooccurrence(
        self, low_lines: Dict[str, List[int]], lines: List[str]
    ) -> Optional[Tuple[CooccurrenceRoute, int, str]]:
        best: Optional[Tuple[int, CooccurrenceRoute, int, str]] = None
        for route in self._taxonomy.cooccurrence_routes:
            ambiguous = [line for token in route.ambiguous_tokens for line in low_lines.get(token, [])]
            context = [line for token in route.context_tokens for line in low_lines.get(token, [])]
            if not ambiguous or not context:
                continue
            distance = min(abs(amb - ctx) for amb in ambiguous for ctx in context)
            if distance > route.window_lines:
                continue
            first_line = min(ambiguous)
            evidence = lines[first_line - 1].strip() if 0 < first_line <= len(lines) else ""
            key = (distance, route.problem_type)
            if best is None or key < (best[0], best[1].problem_type):
                best = (distance, route, first_line, evidence)
        if best is None:
            return None
        return best[1], best[2], best[3]