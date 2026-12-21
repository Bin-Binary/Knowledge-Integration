"""Fault taxonomy configuration with the 11 formal constraints."""

from __future__ import annotations

import re
from typing import Dict, List

from pydantic import Field, field_validator, model_validator

from .contracts import TriageImmutableModel

FRAME_NAME_PATTERN = r"^[A-Z][a-zA-Z0-9_]*$"

FRAME_RELATION_TYPES = (
    "Inherits from",
    "Uses",
    "Subframe of",
    "Precedes",
    "Perspective on",
    "Is Causative of",
    "Is Inchoative of",
    "See also",
)

CAUSAL_RELATION_TYPES = ("Precedes", "Is Causative of", "Is Inchoative of")


def frame_token(problem_type: str) -> str:
    """把 problem_type（小写蛇形）规范化为 FrameDefinition 要求的首字母大写蛇形"""
    token = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in (problem_type or "").strip())
    token = token.strip("_") or "Unknown_fault"
    return token[0].upper() + token[1:]


class ProblemTypeDefinition(TriageImmutableModel):
    problem_type: str = Field(min_length=1)
    category: str = Field(min_length=1)
    patterns: List[str] = Field(min_length=1)
    description: str = ""
    frame_name: str = Field(
        default="",
        description="类型层外键：指向知识底座 FrameDefinition（空表示尚未建立框架映射）",
    )

    @field_validator("frame_name")
    @classmethod
    def _normalize_frame_name(cls, value: str) -> str:
        token = (value or "").strip()
        if token and not re.match(FRAME_NAME_PATTERN, token):
            raise ValueError(f"frame_name 非法: {token!r}（需首字母大写蛇形，如 Artifact_missing）")
        return token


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
    """类型层因果边：与 FrameDefinition.relations（FrameOutgoingRelation）同构，仅存主动正向出边"""

    source_frame: str = Field(min_length=1, pattern=FRAME_NAME_PATTERN)
    target_frame: str = Field(min_length=1, pattern=FRAME_NAME_PATTERN)
    relation_type: str = Field(default="Is Causative of")
    note: str = ""

    @field_validator("relation_type")
    @classmethod
    def _check_relation_type(cls, value: str) -> str:
        token = (value or "").strip()
        if token not in FRAME_RELATION_TYPES:
            raise ValueError(f"relation_type 非法: {token!r}（可选: {list(FRAME_RELATION_TYPES)}）")
        return token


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

    def frame_name_of(self, problem_type: str) -> str:
        """类型层外键：显式声明优先，缺省时按 problem_type 规范化（与建框命名保持同源）"""
        item = self.type_map().get(problem_type)
        if item is None:
            return ""
        return item.frame_name or frame_token(problem_type)

    def problem_type_of_frame(self, frame_name: str) -> str:
        """外键反查：frame_name -> problem_type（未注册框架返回空串）"""
        token = (frame_name or "").strip()
        if not token:
            return ""
        for item in self.problem_types:
            if self.frame_name_of(item.problem_type) == token:
                return item.problem_type
        return ""

    def relations_of(self, frame_name: str) -> List[RelationEdge]:
        """取该框架的主动正向出边（供建框时投影为 FrameOutgoingRelation）"""
        token = (frame_name or "").strip()
        return [edge for edge in self.relations if edge.source_frame == token]

    def relation_map(self) -> Dict[str, List[str]]:
        """frame 因果边 -> problem_type 下游邻接表（仅因果类关系参与剪枝）"""
        adjacency: Dict[str, List[str]] = {}
        for edge in self.relations:
            if edge.relation_type not in CAUSAL_RELATION_TYPES:
                continue
            source = self.problem_type_of_frame(edge.source_frame)
            target = self.problem_type_of_frame(edge.target_frame)
            if source and target and source != target:
                adjacency.setdefault(source, []).append(target)
        return adjacency

    def validate_constraints(self) -> "FaultTaxonomyConfig":
        types = [item.problem_type for item in self.problem_types]
        if len(types) != len(set(types)):
            raise ValueError("C1 违约: problem_type 必须唯一")
        mapped_frames = [item.frame_name for item in self.problem_types if item.frame_name]
        if len(mapped_frames) != len(set(mapped_frames)):
            raise ValueError("C13 违约: frame_name 外键必须一对一，禁止多个 problem_type 指向同一框架")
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
            frames = {self.frame_name_of(pt) for pt in types}
            for edge in self.relations:
                if edge.source_frame not in frames:
                    raise ValueError(f"C12 违约: 边 source_frame {edge.source_frame!r} 未注册")
                if edge.target_frame not in frames:
                    raise ValueError(f"C12 违约: 边 target_frame {edge.target_frame!r} 未注册")
                if edge.source_frame == edge.target_frame:
                    raise ValueError(f"C12 违约: 边禁止自环 {edge.source_frame!r}")
            self._check_dag_acyclic()
        return self

    def _check_dag_acyclic(self) -> None:
        adj: Dict[str, List[str]] = {}
        for edge in self.relations:
            adj.setdefault(edge.source_frame, []).append(edge.target_frame)
            adj.setdefault(edge.target_frame, [])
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