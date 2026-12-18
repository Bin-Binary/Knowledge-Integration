"""Knowledge base advisor stage: query external knowledge through a bridge protocol."""

from __future__ import annotations

from typing import Any, List

from ..contracts import RepairSuggestion, RootCauseCandidate, TriageEnvelope
from ..pipeline_config import PipelineConfig
from ..registry import TriageStageRegistry


@TriageStageRegistry.register("kb_advisor", description="按大类+实体检索知识库修复建议")
class KnowledgeAdvisorStage:
    stage_id = "kb_advisor"

    def __init__(self, pipeline: PipelineConfig, knowledge_bridge: Any = None) -> None:
        self._pipeline = pipeline
        self._bridge = knowledge_bridge

    def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
        outcome = envelope.classification
        if outcome is None or not outcome.candidates:
            return envelope.with_stage(self.stage_id)
        if self._bridge is None:
            return envelope.with_stage(self.stage_id).with_diagnostic("kb_advisor", "skipped: no bridge")
        suggestions: List[RepairSuggestion] = []
        for candidate in outcome.candidates:
            query = self._build_query(candidate)
            solutions = list(self._bridge.search_solutions(query, self._pipeline.kb_limit))
            suggestions.append(
                RepairSuggestion(
                    problem_type=candidate.problem_type,
                    summary=f"{candidate.problem_type}（{candidate.category}）候选修复建议",
                    solutions=solutions,
                    mode="advise_only",
                    auto_fix_ready=bool(solutions),
                )
            )
        return envelope.evolve(repair_suggestions=suggestions).with_stage(self.stage_id)

    def _build_query(self, candidate: RootCauseCandidate) -> str:
        entities = " ".join(f"{key}={value}" for key, value in candidate.extracted_entities.items())
        evidence = candidate.evidence_lines[0] if candidate.evidence_lines else ""
        text = self._pipeline.kb_query_template.format(
            problem_type=candidate.problem_type,
            category=candidate.category,
            entities=entities,
            evidence=evidence,
        )
        return " ".join(text.split())
        
