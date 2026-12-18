"""Deterministic fingerprint and cooccurrence triage strategy."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from ..contracts import (
    ClassificationOutcome,
    RootCauseCandidate,
    RoutePath,
    TriageEnvelope,
)
from ..registry import ClassifierStrategyRegistry
from ..taxonomy import CooccurrenceRoute, FaultTaxonomyConfig
from ..window_slicer import slice_error_windows

_Hit = Tuple[int, str, Dict[str, str], str]


@ClassifierStrategyRegistry.register("deterministic_rule", description="高区分度指纹 + 共现滑窗确定性分类")
class DeterministicRuleStrategy:
    strategy_id = "deterministic_rule"

    def __init__(self, taxonomy: FaultTaxonomyConfig) -> None:
        self._taxonomy = taxonomy
        self._noise = [re.compile(p) for p in taxonomy.noise_drop_patterns]
        self._strong = {
            item.problem_type: [(p, re.compile(p)) for p in item.patterns]
            for item in taxonomy.problem_types
        }
        self._low = {
            token: re.compile(token, re.IGNORECASE)
            for token in taxonomy.low_discriminative_pool
        }

    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope:
        lines = envelope.raw_log.splitlines()
        sliced = slice_error_windows(envelope.raw_log, self._noise)
        hits, low_lines, error_lines = self._scan(sliced)
        outcome, pruned = self._route(hits, low_lines, error_lines, lines)
        envelope = envelope.evolve(classification=outcome).with_diagnostic("strategy", self.strategy_id)
        if pruned:
            envelope = envelope.with_diagnostic("pruned_downstream_types", pruned)
        return envelope

    def _scan(self, sliced: List[Tuple[int, str]]) -> Tuple[Dict[str, List[_Hit]], Dict[str, List[int]], List[str]]:
        hits: Dict[str, List[_Hit]] = {}
        low_lines: Dict[str, List[int]] = {t: [] for t in self._taxonomy.low_discriminative_pool}
        error_lines: List[str] = []
        for number, raw in sliced:
            strong_hit = False
            for pt, patterns in self._strong.items():
                for pattern, compiled in patterns:
                    match = compiled.search(raw)
                    if not match:
                        continue
                    strong_hit = True
                    groups = {k: v for k, v in match.groupdict().items() if v}
                    hits.setdefault(pt, []).append((number, pattern, groups, raw.strip()))
            for token, compiled_low in self._low.items():
                if compiled_low.search(raw):
                    low_lines[token].append(number)
            if not strong_hit and any(w in raw.lower() for w in ("error", "failed", "exception")):
                error_lines.append(raw.strip())
        return hits, low_lines, error_lines

    def _route(
        self,
        hits: Dict[str, List[_Hit]],
        low_lines: Dict[str, List[int]],
        error_lines: List[str],
        lines: List[str],
    ) -> Tuple[ClassificationOutcome, List[str]]:
        if len(hits) == 1:
            pt = next(iter(hits))
            cand = self._candidate(pt, hits[pt], 0.9)
            return ClassificationOutcome(
                route_path=RoutePath.DIRECT_LOCKED, candidates=[cand],
                core_fields=self._converge(pt, cand.evidence_lines),
                strategy_id=self.strategy_id, rationale="单一高区分度大类命中",
            ), []
        if len(hits) >= 2:
            pruned = self._prune_downstream(set(hits)) if self._taxonomy.relations else []
            effective = {t: h for t, h in hits.items() if t not in pruned} if pruned else hits
            if len(effective) == 1:
                pt = next(iter(effective))
                cand = self._candidate(pt, effective[pt], 0.9)
                return ClassificationOutcome(
                    route_path=RoutePath.DIRECT_LOCKED, candidates=[cand],
                    core_fields=self._converge(pt, cand.evidence_lines),
                    strategy_id=self.strategy_id,
                    rationale=f"DAG 剪枝下游级联项 {pruned}，锁定根因",
                ), pruned
            candidates = sorted(
                (self._candidate(pt, g, 0.6) for pt, g in effective.items()),
                key=lambda c: (c.first_seen_line, c.problem_type),
            )
            primary = candidates[0]
            rationale = f"DAG 剪枝下游 {pruned}，剩余无因果边大类扁平收口" if pruned else "多类强指纹扁平收口，放弃跨类因果链"
            return ClassificationOutcome(
                route_path=RoutePath.CASCADE_CANDIDATES, candidates=candidates,
                core_fields=self._converge(primary.problem_type, primary.evidence_lines),
                strategy_id=self.strategy_id, rationale=rationale,
            ), pruned
        cooccurrence = self._match_cooccurrence(low_lines, lines)
        if cooccurrence is not None:
            route, first_line, evidence = cooccurrence
            cand = RootCauseCandidate(
                problem_type=route.problem_type,
                category=self._taxonomy.category_of(route.problem_type),
                matched_pattern="cooccurrence", first_seen_line=first_line,
                evidence_lines=[evidence] if evidence else [], confidence=0.5,
            )
            return ClassificationOutcome(
                route_path=RoutePath.COOCCURRENCE_FALLBACK, candidates=[cand],
                core_fields=self._converge(route.problem_type, cand.evidence_lines),
                strategy_id=self.strategy_id, rationale="弱词局部滑窗共现触发",
            ), []
        return ClassificationOutcome(
            route_path=RoutePath.UNKNOWN_NEEDS_AI, candidates=[], core_fields={},
            unknown_fragments=error_lines[:10], strategy_id=self.strategy_id,
            rationale="无强指纹且无局部共现",
        ), []

    def _candidate(self, pt: str, hits: List[_Hit], confidence: float) -> RootCauseCandidate:
        ordered = sorted(hits, key=lambda h: h[0])
        entities: Dict[str, str] = {}
        evidence: List[str] = []
        for _, pattern, groups, text in ordered:
            entities.update(groups)
            if text and text not in evidence:
                evidence.append(text)
        return RootCauseCandidate(
            problem_type=pt, category=self._taxonomy.category_of(pt),
            matched_pattern=ordered[0][1], first_seen_line=ordered[0][0],
            extracted_entities=entities, evidence_lines=evidence[:5], confidence=confidence,
        )

    def _converge(self, pt: str, evidence_lines: List[str]) -> Dict[str, str]:
        rules = [r for r in self._taxonomy.convergence_rules if r.problem_type == pt]
        defaults = [r for r in rules if not r.low_token_patterns]
        merged: Dict[str, str] = dict(defaults[0].core_fields) if defaults else {}
        blob = "\n".join(evidence_lines)
        for rule in sorted((r for r in rules if r.low_token_patterns), key=lambda r: len(r.low_token_patterns)):
            if all(self._low.get(t, re.compile(t, re.IGNORECASE)).search(blob) for t in rule.low_token_patterns):
                merged.update(rule.core_fields)
        return merged

    def _prune_downstream(self, hit_types: Set[str]) -> List[str]:
        adj: Dict[str, List[str]] = {}
        for edge in self._taxonomy.relations:
            adj.setdefault(edge.source, []).append(edge.target)
        pruned: List[str] = []
        for u in hit_types:
            visited, stack = set(), list(adj.get(u, []))
            while stack:
                node = stack.pop()
                if node not in visited:
                    visited.add(node)
                    stack.extend(adj.get(node, []))
            pruned.extend(v for v in sorted(hit_types) if v != u and v in visited and v not in pruned)
        return pruned

    def _match_cooccurrence(
        self, low_lines: Dict[str, List[int]], lines: List[str]
    ) -> Optional[Tuple[CooccurrenceRoute, int, str]]:
        best: Optional[Tuple[int, CooccurrenceRoute, int, str]] = None
        for route in self._taxonomy.cooccurrence_routes:
            ambiguous = [ln for t in route.ambiguous_tokens for ln in low_lines.get(t, [])]
            context = [ln for t in route.context_tokens for ln in low_lines.get(t, [])]
            if not ambiguous or not context:
                continue
            distance = min(abs(a - c) for a in ambiguous for c in context)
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
