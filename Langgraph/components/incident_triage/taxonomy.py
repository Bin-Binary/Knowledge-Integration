"""Fault taxonomy configuration with the 11 formal constraints."""

from __future__ import annotations

import re
from typing import Dict, List

from pydantic import Field, model_validator

from .contracts import TriageImmutableModel


class ProblemTypeDefinition(TriageImmutableModel):
    problem_type: str = Field(min_length=1)
    category: str = Field(min_length=1)
    patterns: List[str] = Field(min_length=1)
    description: str = ""


class ConvergenceRule(TriageImmutableModel):
    problem_type: str = Field(min_length=1)
    low_token_patterns: List[str] = Field(default_factory=list)
    core_fields: Dict[str, str] = Field(default_factory=dict)


class CooccurrenceRoute(TriageImmutableModel):
    problem_type: str = Field(min_length=1)
    ambiguous_tokens: List[str] = Field(default_factory=list)
    context_tokens: List[str] = Field(default_factory=list)
    window_lines: int = Field(default=3, ge=1)


class RelationEdge(TriageImmutableModel):
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    relation_type: str = "Causative"
    weight: float = 1.0


class FaultTaxonomyConfig(TriageImmutableModel):
    problem_types: List[ProblemTypeDefinition] = Field(min_length=1)
    low_discriminative_pool: List[str] = Field(default_factory=list)
    noise_drop_patterns: List[str] = Field(default_factory=list)
    cooccurrence_routes: List[CooccurrenceRoute] = Field(default_factory=list)
    convergence_rules: List[ConvergenceRule] = Field(default_factory=list)
    relations: List[RelationEdge] = Field(default_factory=list)

    @model_validator(mode="after")
    def _enforce_constraints(self) -> "FaultTaxonomyConfig":
        return self.validate_constraints()

    def type_map(self) -> Dict[str, ProblemTypeDefinition]:
        return {item.problem_type: item for item in self.problem_types}

    def category_of(self, problem_type: str) -> str:
        item = self.type_map().get(problem_type)
        return item.category if item else "unknown"

    def validate_constraints(self) -> "FaultTaxonomyConfig":
        types = [item.problem_type for item in self.problem_types]
        if len(types) != len(set(types)):
            raise ValueError("C1 违约: problem_type 必须唯一")
        strong: Dict[str, str] = {}
        for item in self.problem_types:
            if len(item.patterns) != len(set(item.patterns)):
                raise ValueError(f"C6 违约: {item.problem_type} 类内指纹重复")
            for pattern in item.patterns:
                try:
                    re.compile(pattern)
                except re.error as exc:
                    raise ValueError(f"指纹正则非法: {pattern!r} ({exc})") from exc
                owner = strong.get(pattern)
                if owner is not None:
                    raise ValueError(f"C3 违约: 指纹 {pattern!r} 同时属于 {owner} 与 {item.problem_type}")
                strong[pattern] = item.problem_type
        low = set(self.low_discriminative_pool)
        overlap = set(strong) & low
        if overlap:
            raise ValueError(f"C5 违约: 强弱证据重叠 {sorted(overlap)}")
        noise = set(self.noise_drop_patterns)
        if noise & set(strong):
            raise ValueError(f"C7 违约: 噪声与强指纹重叠 {sorted(noise & set(strong))}")
        if noise & low:
            raise ValueError(f"C7 违约: 噪声与弱词池重叠 {sorted(noise & low)}")
        for pattern in self.noise_drop_patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"噪声正则非法: {pattern!r} ({exc})") from exc
        known = set(types)
        for route in self.cooccurrence_routes:
            if route.problem_type not in known:
                raise ValueError(f"C11 违约: 共现目标 {route.problem_type!r} 未定义")
            if not route.ambiguous_tokens:
                raise ValueError(f"C11 违约: {route.problem_type} 共现歧义词为空")
            if route.window_lines < 1:
                raise ValueError(f"C9 违约: {route.problem_type} 滑窗下界非法")
            missing_amb = set(route.ambiguous_tokens) - low
            if missing_amb:
                raise ValueError(f"C2 违约: 歧义词不在弱词池 {sorted(missing_amb)}")
            missing_ctx = set(route.context_tokens) - low
            if missing_ctx:
                raise ValueError(f"C10 违约: 上下文词不在弱词池 {sorted(missing_ctx)}")
        for token in self.low_discriminative_pool:
            try:
                re.compile(token)
            except re.error as exc:
                raise ValueError(f"弱词正则非法: {token!r} ({exc})") from exc
        if self.relations:
            for edge in self.relations:
                if edge.source not in known:
                    raise ValueError(f"C12 违约: 边 source {edge.source!r} 未定义")
                if edge.target not in known:
                    raise ValueError(f"C12 违约: 边 target {edge.target!r} 未定义")
            self._check_dag_acyclic()
        return self

    def _check_dag_acyclic(self) -> None:
        adj: Dict[str, List[str]] = {}
        for edge in self.relations:
            adj.setdefault(edge.source, []).append(edge.target)
            adj.setdefault(edge.target, [])
        WHITE, GRAY, BLACK = 0, 1, 2
        color: Dict[str, int] = {node: WHITE for node in adj}

        def _dfs(node: str) -> None:
            color[node] = GRAY
            for child in adj.get(node, []):
                if color.get(child, WHITE) == GRAY:
                    raise ValueError("C12 违约: relations 存在循环依赖")
                if color.get(child, WHITE) == WHITE:
                    _dfs(child)
            color[node] = BLACK

        for node in adj:
            if color[node] == WHITE:
                _dfs(node)
                
