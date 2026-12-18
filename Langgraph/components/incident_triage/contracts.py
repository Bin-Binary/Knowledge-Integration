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
class KnowledgeBridgeProtocol(Protocol):
    def search_solutions(self, query: str, limit: int = 3) -> Sequence[KnowledgeSolution]:
        ...

    def save_debug_card(self, payload: Dict[str, Any]) -> str:
        ...


@runtime_checkable
class TriageEvolutionBridgeProtocol(Protocol):
    def emit_debug_proposal(self, payload: Dict[str, Any]) -> str:
        """生命周期 1：将在线兜底产出的规则草案与错误切片落盘 10_inbox/debug/，返回 proposal_id"""
        ...

    def delegate_verification(self, proposal_id: str, problem_context: Dict[str, Any]) -> str:
        """生命周期 2（委托模式）：向下游知识库/规划代理派发问题驱动实战校验任务，返回 task_id"""
        ...
