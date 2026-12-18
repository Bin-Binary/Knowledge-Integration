"""Coarse classification stage: runs the pluggable classifier strategy chain."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..contracts import TriageEnvelope
from ..pipeline_config import PipelineConfig
from ..registry import ClassifierStrategyRegistry, TriageStageRegistry
from ..taxonomy import FaultTaxonomyConfig


@TriageStageRegistry.register("coarse_classify", description="粗粒度故障定界（可插拔策略链）")
class CoarseClassifyStage:
    stage_id = "coarse_classify"

    def __init__(
        self,
        taxonomy: FaultTaxonomyConfig,
        pipeline: PipelineConfig,
        llm_client: Any = None,
    ) -> None:
        self._taxonomy = taxonomy
        self._pipeline = pipeline
        self._llm_client = llm_client
        self._strategies: Optional[List[Any]] = None

    def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
        if self._strategies is None:
            context: Dict[str, Any] = {"taxonomy": self._taxonomy, "llm_client": self._llm_client}
            self._strategies = [
                ClassifierStrategyRegistry.create(strategy_id, context)
                for strategy_id in self._pipeline.classifier_chain
            ]
        current = envelope
        for strategy in self._strategies:
            current = strategy.classify(current)
        return current.with_stage(self.stage_id)
        
