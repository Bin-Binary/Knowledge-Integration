"""Incident triage immutable contracts and bridge protocols."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional, Protocol, Sequence, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class TriageImmutableModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    def evolve(self, **updates: Any) -> "TriageImmutableModel":
        return self.model_copy(update=updates)


class RoutePath(str, Enum):
    DIRECT_LOCKED = "DIRECT_LOCKED"
    CASCADE_CANDIDATES = "CASCADE_CANDIDATES"
    COOCCURRENCE_FALLBACK = "COOCCURRENCE_FALLBACK"
    UNKNOWN_NEEDS_AI = "UNKNOWN_NEEDS_AI"


class RootCauseCandidate(TriageImmutableModel):
    problem_type: str = Field(min_length=1)
    category: str = Field(min_length=1)
    matched_pattern: str = ""
    first_seen_line: int = Field(default=1, ge=1)
    extracted_entities: Dict[str, str] = Field(default_factory=dict)
    evidence_lines: List[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class FaultInstance(TriageImmutableModel):
    """故障实例层：把 frame 类型层的核心 FE 角色绑定到具体取值（type ↔ instance 分离）"""

    frame_name: str = Field(min_length=1)
    fillers: Dict[str, str] = Field(default_factory=dict)
    evidence_lines: List[str] = Field(default_factory=list)
    source_info_id: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class ClassificationOutcome(TriageImmutableModel):
    route_path: RoutePath
    candidates: List[RootCauseCandidate] = Field(default_factory=list)
    core_fields: Dict[str, str] = Field(default_factory=dict)
    unknown_fragments: List[str] = Field(default_factory=list)
    strategy_id: str = ""
    rationale: str = ""

    @property
    def primary(self) -> Optional[RootCauseCandidate]:
        return self.candidates[0] if self.candidates else None


class KnowledgeSolution(TriageImmutableModel):
    solution_id: str = Field(min_length=1)
    title: str = ""
    content: str = ""
    score: float = 0.0


class RepairSuggestion(TriageImmutableModel):
    problem_type: str = Field(min_length=1)
    summary: str = ""
    solutions: List[KnowledgeSolution] = Field(default_factory=list)
    mode: str = "advise_only"
    auto_fix_ready: bool = False


class DownstreamActionDirective(TriageImmutableModel):
    directive: str = Field(min_length=1)
    matched_action_id: str = ""
    requires_human_review: bool = False
    human_review_card_id: str = ""
    notes: str = ""


class TriageEnvelope(TriageImmutableModel):
    incident_id: str = Field(min_length=1)
    raw_log: str = ""
    source: str = ""
    classification: Optional[ClassificationOutcome] = None
    repair_suggestions: List[RepairSuggestion] = Field(default_factory=list)
    action_directive: Optional[DownstreamActionDirective] = None
    diagnostics: Dict[str, Any] = Field(default_factory=dict)
    stage_trace: List[str] = Field(default_factory=list)

    def with_stage(self, stage_id: str) -> "TriageEnvelope":
        return self.evolve(stage_trace=[*self.stage_trace, stage_id])

    def with_diagnostic(self, key: str, value: Any) -> "TriageEnvelope":
        return self.evolve(diagnostics={**self.diagnostics, key: value})


@runtime_checkable
class TriageLLMProtocol(Protocol):
    """结构化 LLM 客户端契约：UNKNOWN 兜底聚类策略的唯一依赖"""

    def generate_structured(self, messages: List[Dict[str, str]], response_schema: Any, **kwargs: Any) -> Any:
        ...


@runtime_checkable
class KnowledgeBridgeProtocol(Protocol):
    def search_solutions(self, query: str, limit: int = 3) -> Sequence[KnowledgeSolution]:
        ...

    def solutions_by_frame(self, frame_name: str, limit: int = 3) -> Sequence[KnowledgeSolution]:
        """确定性直取：按类型层 frame_name 精确召回，缺失时返回空列表由模糊检索兜底"""
        ...

    def save_debug_card(self, payload: Dict[str, Any]) -> str:
        ...


@runtime_checkable
class TriageEvolutionBridgeProtocol(Protocol):
    def emit_debug_proposal(self, payload: Dict[str, Any]) -> str:
        """生命周期 1：把在线兜底产出的规则草案与错误切片统一落盘 frame_vault，返回 proposal_id"""
        ...

    def delegate_verification(self, proposal_id: str, problem_context: Dict[str, Any]) -> str:
        """生命周期 2（委托模式）：向知识底座派发问题驱动实战校验任务，验真通过则把草稿框架升级为 verified"""
        ...