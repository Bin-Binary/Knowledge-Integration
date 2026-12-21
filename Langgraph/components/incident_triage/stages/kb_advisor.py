"""Knowledge base advisor stage: frame 精确直取优先，模糊检索兜底。"""

from __future__ import annotations

from typing import Any, List

from ..contracts import RepairSuggestion, RootCauseCandidate, TriageEnvelope
from ..pipeline_config import PipelineConfig
from ..registry import TriageStageRegistry
from ..taxonomy import FaultTaxonomyConfig


@TriageStageRegistry.register("kb_advisor", description="按 frame 外键直取 + 大类/实体模糊检索修复建议")
class KnowledgeAdvisorStage:
    stage_id = "kb_advisor"

    def __init__(
        self,
        pipeline: PipelineConfig,
        taxonomy: FaultTaxonomyConfig,
        knowledge_bridge: Any = None,
    ) -> None:
        self._pipeline = pipeline
        self._taxonomy = taxonomy
        self._bridge = knowledge_bridge

    def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
        outcome = envelope.classification
        if outcome is None or not outcome.candidates:
            return envelope.with_stage(self.stage_id)
        if self._bridge is None:
            return envelope.with_stage(self.stage_id).with_diagnostic("kb_advisor", "skipped: no bridge")
        suggestions: List[RepairSuggestion] = []
        for candidate in outcome.candidates:
            solutions = self._resolve_solutions(candidate)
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

    def _resolve_solutions(self, candidate: RootCauseCandidate) -> List[Any]:
        """一层：类型层 frame_name 精确直取；二层：模板查询串模糊检索兜底"""
        frame_name = self._taxonomy.frame_name_of(candidate.problem_type)
        if frame_name:
            getter = getattr(self._bridge, "solutions_by_frame", None)
            if callable(getter):
                exact = list(getter(frame_name, self._pipeline.kb_limit))
                if exact:
                    return exact
        return list(self._bridge.search_solutions(self._build_query(candidate), self._pipeline.kb_limit))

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