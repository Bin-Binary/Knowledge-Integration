"""Loader that compiles external ``corpora/20_wiki/`` partitioned YAML into FaultTaxonomyConfig."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Union

import yaml

from .taxonomy import (
    CooccurrenceRoute,
    ConvergenceRule,
    FaultTaxonomyConfig,
    ProblemTypeDefinition,
    RelationEdge,
)


def _read_yaml(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}


def _load_noise_pool(wiki_dir: Path) -> Dict[str, Any]:
    data = _read_yaml(wiki_dir / "noise_pool.yaml")
    noise_drop: List[str] = list(data.get("discard_patterns", []))
    pool: List[str] = []
    low_tokens = data.get("low_discriminative_tokens", {})
    if isinstance(low_tokens, dict):
        for group in low_tokens.values():
            if isinstance(group, list):
                pool.extend(group)
            elif isinstance(group, str):
                pool.append(group)
    elif isinstance(low_tokens, list):
        pool.extend(low_tokens)
    return {"noise_drop_patterns": noise_drop, "low_discriminative_pool": pool}


def _load_issues(wiki_dir: Path) -> Dict[str, List[Any]]:
    problem_types: List[ProblemTypeDefinition] = []
    convergence_rules: List[ConvergenceRule] = []
    issues_dir = wiki_dir / "issues_categorize"
    if issues_dir.is_dir():
        for path in sorted(issues_dir.glob("*.yaml")):
            if path.name.startswith("_"):
                continue
            data = _read_yaml(path)
            for item in data.get("problem_types", []):
                problem_types.append(ProblemTypeDefinition(**item))
            for item in data.get("convergence_rules", []):
                convergence_rules.append(ConvergenceRule(**item))
    return {"problem_types": problem_types, "convergence_rules": convergence_rules}


def _load_cooccurrence(wiki_dir: Path) -> List[CooccurrenceRoute]:
    data = _read_yaml(wiki_dir / "co_occurrence.yaml")
    return [CooccurrenceRoute(**item) for item in data.get("cooccurrence_routes", [])]


def _load_relations(wiki_dir: Path) -> List[RelationEdge]:
    data = _read_yaml(wiki_dir / "relations.yaml")
    return [RelationEdge(**item) for item in data.get("relations", [])]


def load_taxonomy_from_wiki(wiki_dir: Union[str, Path]) -> FaultTaxonomyConfig:
    """Compile partitioned wiki YAML files into a validated ``FaultTaxonomyConfig``."""
    wiki = Path(wiki_dir)
    noise = _load_noise_pool(wiki)
    issues = _load_issues(wiki)
    config_dict: Dict[str, Any] = {
        **noise,
        **issues,
        "cooccurrence_routes": _load_cooccurrence(wiki),
        "relations": _load_relations(wiki),
    }
    return FaultTaxonomyConfig.model_validate(config_dict)
