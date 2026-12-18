"""Post classification routing stage: match action rules and emit downstream directive."""

from __future__ import annotations

from typing import Any

from ..contracts import DownstreamActionDirective, TriageEnvelope
from ..pipeline_config import PipelineConfig
from ..registry import TriageStageRegistry


@TriageStageRegistry.register("post_route_action", description="按路由与动作规则生成下游指令")
class PostRouteActionStage:
    stage_id = "post_route_action"

    def __init__(self, pipeline: PipelineConfig, knowledge_bridge: Any = None) -> None:
        self._pipeline = pipeline
        self._bridge = knowledge_bridge

    def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
        outcome = envelope.classification
        if outcome is None:
            return envelope.with_stage(self.stage_id)
        primary = outcome.primary
        problem_type = primary.problem_type if primary else None
        rule = self._pipeline.match_action(outcome.route_path, problem_type)
        if rule is None:
            fallback = DownstreamActionDirective(
                directive=self._pipeline.default_directive,
                requires_human_review=True,
                notes="未匹配动作规则，降级人工复核",
            )
            return envelope.evolve(action_directive=fallback).with_stage(self.stage_id)
        card_id = ""
        if rule.emit_human_review_card and self._bridge is not None:
            card_id = self._bridge.save_debug_card(
                {
                    "incident_id": envelope.incident_id,
                    "source": envelope.source,
                    "route_path": outcome.route_path.value,
                    "problem_type": problem_type,
                    "core_fields": outcome.core_fields,
                    "candidates": [item.model_dump() for item in outcome.candidates],
                }
            )
        directive = DownstreamActionDirective(
            directive=rule.directive,
            matched_action_id=rule.action_id,
            requires_human_review=rule.requires_human_review,
            human_review_card_id=card_id,
            notes=rule.notes,
        )
        return envelope.evolve(action_directive=directive).with_stage(self.stage_id)
        
