"""Triage engine: loads cohesive configs and runs the self-discovered plugin pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .contracts import TriageEnvelope
from .pipeline_config import PipelineConfig, load_pipeline, load_taxonomy
from .registry import TriageStageRegistry
from .taxonomy import FaultTaxonomyConfig

_CONFIG_DIR = Path(__file__).parent / "configs"


def default_config_dir() -> Path:
    return _CONFIG_DIR


class TriageEngine:
    def __init__(
        self,
        taxonomy_path: Optional[str] = None,
        pipeline_path: Optional[str] = None,
        taxonomy: Optional[FaultTaxonomyConfig] = None,
        pipeline: Optional[PipelineConfig] = None,
        knowledge_bridge: Any = None,
        llm_client: Any = None,
    ) -> None:
        taxonomy_file = Path(taxonomy_path) if taxonomy_path else _CONFIG_DIR / "taxonomy.json"
        pipeline_file = Path(pipeline_path) if pipeline_path else _CONFIG_DIR / "pipeline.json"
        self._taxonomy = taxonomy if taxonomy is not None else load_taxonomy(taxonomy_file)
        self._pipeline = pipeline if pipeline is not None else load_pipeline(pipeline_file)
        self._context: Dict[str, Any] = {
            "taxonomy": self._taxonomy,
            "pipeline": self._pipeline,
            "knowledge_bridge": knowledge_bridge,
            "llm_client": llm_client,
            "engine": self,
        }
        self._stages: Optional[List[Any]] = None

    @property
    def taxonomy(self) -> FaultTaxonomyConfig:
        return self._taxonomy

    @property
    def pipeline(self) -> PipelineConfig:
        return self._pipeline

    def stage_ids(self) -> List[str]:
        return list(self._pipeline.stages)

    def triage(self, raw_log: str, incident_id: str, source: str = "") -> TriageEnvelope:
        envelope = TriageEnvelope(incident_id=incident_id, raw_log=raw_log, source=source)
        for stage in self._resolve_stages():
            envelope = stage.process(envelope)
        return envelope

    def _resolve_stages(self) -> List[Any]:
        if self._stages is None:
            TriageStageRegistry.discover()
            self._stages = [
                TriageStageRegistry.create(stage_id, self._context)
                for stage_id in self._pipeline.stages
            ]
        return self._stages