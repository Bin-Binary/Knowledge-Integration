"""Pipeline configuration models and JSON loaders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from pydantic import Field, model_validator

from .contracts import RoutePath, TriageImmutableModel
from .taxonomy import FaultTaxonomyConfig


class ActionRule(TriageImmutableModel):
    action_id: str = Field(min_length=1)
    directive: str = Field(min_length=1)
    route_paths: List[str] = Field(min_length=1)
    problem_types: List[str] = Field(default_factory=list)
    requires_human_review: bool = False
    emit_human_review_card: bool = False
    notes: str = ""


class PipelineConfig(TriageImmutableModel):
    stages: List[str] = Field(min_length=1)
    classifier_chain: List[str] = Field(min_length=1)
    post_classification_actions: List[ActionRule] = Field(default_factory=list)
    kb_query_template: str = "{problem_type} {entities} {evidence}"
    kb_limit: int = Field(default=3, ge=1)
    default_directive: str = "manual_review"

    @model_validator(mode="after")
    def _check_route_paths(self) -> "PipelineConfig":
        known = {path.value for path in RoutePath}
        for rule in self.post_classification_actions:
            unknown = set(rule.route_paths) - known
            if unknown:
                raise ValueError(f"未知 route_path: {sorted(unknown)}")
        return self

    def match_action(self, route_path: RoutePath, problem_type: Optional[str]) -> Optional[ActionRule]:
        for rule in self.post_classification_actions:
            if route_path.value not in rule.route_paths:
                continue
            if rule.problem_types and problem_type not in rule.problem_types:
                continue
            return rule
        return None


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"配置不存在: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_taxonomy(path: Path) -> FaultTaxonomyConfig:
    return FaultTaxonomyConfig.model_validate(_read_json(path))


def load_pipeline(path: Path) -> PipelineConfig:
    return PipelineConfig.model_validate(_read_json(path))
    
