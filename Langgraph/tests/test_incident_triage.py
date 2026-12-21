"""Independent acceptance tests for the self-contained incident_triage package."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

_COMPONENTS = Path(__file__).resolve().parents[1] / "components"
if str(_COMPONENTS) not in sys.path:
    sys.path.insert(0, str(_COMPONENTS))

from incident_triage import (  # noqa: E402
    ClassifierStrategyRegistry,
    CooccurrenceRoute,
    FaultTaxonomyConfig,
    KnowledgeSolution,
    ProblemTypeDefinition,
    RoutePath,
    TriageEngine,
    TriageEnvelope,
    TriageStageRegistry,
    default_config_dir,
    load_pipeline,
    load_taxonomy,
)
from incident_triage.stages.coarse_classify import CoarseClassifyStage  # noqa: E402
from incident_triage.stages.post_route_action import PostRouteActionStage  # noqa: E402

_FETCH_CORE = {
    "conflict_type": "Artifact_Missing",
    "target_component": "3rd_Party",
    "blocked_stage": "Fetch/Download",
}


class FakeBridge:
    def __init__(self) -> None:
        self.cards = []

    def search_solutions(self, query, limit=3):
        return [KnowledgeSolution(solution_id="SOL-1", title="fix", content=query, score=0.9)]

    def save_debug_card(self, payload):
        self.cards.append(payload)
        return f"CARD-{len(self.cards)}"


class FakeLLM:
    def generate_structured_json(self, system_prompt, user_content):
        return {"problem_type": "mystery_failure", "patterns": ["MysteryError"], "summary": "new"}


def _taxonomy(**overrides):
    base = dict(
        problem_types=[ProblemTypeDefinition(problem_type="build_fail", category="build", patterns=["BuildFailure(?P<detail>.*)"])],
        low_discriminative_pool=["timeout", "network"],
        noise_drop_patterns=["修复超时"],
    )
    base.update(overrides)
    return FaultTaxonomyConfig(**base)


def test_default_cohesive_configs_load_and_validate():
    engine = TriageEngine()
    assert engine.taxonomy.validate_constraints() is engine.taxonomy
    assert engine.stage_ids() == ["coarse_classify", "kb_advisor", "post_route_action", "evolution_emitter"]
    assert load_taxonomy(default_config_dir() / "taxonomy.json").problem_types
    assert load_pipeline(default_config_dir() / "pipeline.json").classifier_chain


def test_constraint_violations_are_rejected():
    dup = [
        ProblemTypeDefinition(problem_type="a", category="build", patterns=["Dup"]),
        ProblemTypeDefinition(problem_type="b", category="build", patterns=["Dup"]),
    ]
    with pytest.raises(ValueError, match="C3"):
        _taxonomy(problem_types=dup)
    with pytest.raises(ValueError, match="C5"):
        _taxonomy(problem_types=[ProblemTypeDefinition(problem_type="a", category="build", patterns=["timeout"])])
    with pytest.raises(ValueError, match="C2"):
        _taxonomy(cooccurrence_routes=[CooccurrenceRoute(problem_type="build_fail", ambiguous_tokens=["disk"], context_tokens=["network"])])
    with pytest.raises(ValueError, match="C11"):
        _taxonomy(cooccurrence_routes=[CooccurrenceRoute(problem_type="ghost", ambiguous_tokens=["timeout"], context_tokens=["network"])])
    with pytest.raises(ValueError, match="C7"):
        _taxonomy(noise_drop_patterns=["timeout"])


@pytest.mark.parametrize(
    ("raw_log", "problem_type", "entities", "core"),
    [
        (
            "backup artget error. source file not exist: ***//tool_links/artget",
            "artifact_missing",
            {"artifact_path": "***//tool_links/artget"},
            _FETCH_CORE,
        ),
        (
            "decompress glog package failed",
            "artifact_missing",
            {"package": "glog"},
            _FETCH_CORE,
        ),
        (
            "fatal error: glog/logging.h: No such file or directory",
            "compile_error",
            {"header": "glog/logging.h"},
            {"conflict_type": "ABI_API_Incompatible", "target_component": "3rd_Party", "blocked_stage": "Compile"},
        ),
        (
            "undefined reference to foo",
            "link_error",
            {"symbol": "foo"},
            {"conflict_type": "ABI_API_Incompatible", "target_component": "系统动态库(.so/.dll)", "blocked_stage": "Link"},
        ),
    ],
)
def test_direct_locked_entities_and_convergence(raw_log, problem_type, entities, core):
    env = TriageEngine().triage(raw_log, "INC-D")
    outcome = env.classification
    assert outcome.route_path is RoutePath.DIRECT_LOCKED
    assert outcome.candidates[0].problem_type == problem_type
    assert outcome.candidates[0].extracted_entities == entities
    assert outcome.core_fields == core
    assert env.action_directive.directive == "dispatch_repair_task"
    assert env.stage_trace == ["coarse_classify", "kb_advisor", "post_route_action", "evolution_emitter"]


def test_cascade_is_flat_and_ordered():
    log = "\n".join(
        [
            "backup artget error. source file not exist: ***//tool_links/artget",
            "collecting artifacts",
            "fatal error: glog/logging.h: No such file or directory",
            "FAILED tests/test_api.py::test_health - AssertionError: 500",
        ]
    )
    env = TriageEngine(knowledge_bridge=FakeBridge()).triage(log, "INC-C")
    outcome = env.classification
    assert outcome.route_path is RoutePath.CASCADE_CANDIDATES
    assert [c.problem_type for c in outcome.candidates] == ["artifact_missing", "compile_error"]
    assert [c.first_seen_line for c in outcome.candidates] == [1, 3]
    assert env.diagnostics["pruned_downstream_types"] == ["test_failure"]
    assert outcome.core_fields == _FETCH_CORE
    assert env.action_directive.directive == "emit_human_review_card"
    assert env.action_directive.human_review_card_id == "CARD-1"


def test_cooccurrence_window_triggers():
    lines = [f"step {i} ok" for i in range(1, 101)]
    lines[9] = "pip download torch wheel"
    lines[14] = "Timeout while fetching wheel"
    env = TriageEngine().triage("\n".join(lines), "INC-W")
    outcome = env.classification
    assert outcome.route_path is RoutePath.COOCCURRENCE_FALLBACK
    assert outcome.candidates[0].problem_type == "dependency_resolution"
    assert outcome.candidates[0].first_seen_line == 15
    assert outcome.core_fields == _FETCH_CORE
    assert env.action_directive.directive == "request_human_confirmation"


def test_cooccurrence_respects_window():
    lines = [f"step {i} ok" for i in range(1, 101)]
    lines[0] = "pip install requests"
    lines[99] = "Timeout waiting for index"
    env = TriageEngine().triage("\n".join(lines), "INC-W2")
    assert env.classification.route_path is RoutePath.UNKNOWN_NEEDS_AI


def test_noise_lines_are_ignored():
    env = TriageEngine().triage("修复超时\nERROR: No matching distribution found for torch", "INC-N")
    assert env.classification.route_path is RoutePath.DIRECT_LOCKED
    assert env.classification.candidates[0].first_seen_line == 2


def test_unknown_escalates_and_llm_proposes():
    env = TriageEngine(llm_client=FakeLLM()).triage("mysterious crash while assembling", "INC-U")
    assert env.classification.route_path is RoutePath.UNKNOWN_NEEDS_AI
    assert env.classification.candidates == []
    assert env.action_directive.directive == "escalate_ai_clustering"
    assert env.diagnostics["llm_proposal"]["problem_type"] == "mystery_failure"


def test_kb_advisor_populates_suggestions():
    env = TriageEngine(knowledge_bridge=FakeBridge()).triage("ERROR: No matching distribution found for numpy", "INC-K")
    assert len(env.repair_suggestions) == 1
    assert env.repair_suggestions[0].mode == "advise_only"
    assert env.repair_suggestions[0].solutions[0].solution_id == "SOL-1"


def test_envelope_is_immutable_and_evolvable():
    env = TriageEnvelope(incident_id="INC-I", raw_log="x")
    with pytest.raises(ValidationError):
        env.incident_id = "other"
    clone = env.evolve(source="group://a")
    assert clone.source == "group://a" and env.source == ""


def test_registry_autodiscovery():
    TriageStageRegistry.discover()
    ClassifierStrategyRegistry.discover()
    assert "coarse_classify" in TriageStageRegistry
    assert "deterministic_rule" in ClassifierStrategyRegistry


def test_stages_run_independently():
    taxonomy = load_taxonomy(default_config_dir() / "taxonomy.json")
    pipeline = load_pipeline(default_config_dir() / "pipeline.json")
    env = TriageEnvelope(incident_id="INC-S", raw_log="ERROR: No matching distribution found for numpy")
    env = CoarseClassifyStage(taxonomy=taxonomy, pipeline=pipeline).process(env)
    assert env.classification.route_path is RoutePath.DIRECT_LOCKED
    assert env.classification.candidates[0].extracted_entities["package"] == "numpy"
    env = PostRouteActionStage(pipeline=pipeline).process(env)
    assert env.action_directive.directive == "dispatch_repair_task"
    assert env.stage_trace == ["coarse_classify", "post_route_action"]


def test_external_config_override(tmp_path):
    taxonomy = {
        "problem_types": [{"problem_type": "custom_type", "category": "custom", "patterns": ["MysteryAlert: (?P<detail>[^\\n]+)"]}],
        "low_discriminative_pool": [],
        "noise_drop_patterns": [],
        "cooccurrence_routes": [],
        "convergence_rules": [{"problem_type": "custom_type", "low_token_patterns": [], "core_fields": {"failure_domain": "custom"}}],
    }
    pipeline = {
        "stages": ["coarse_classify", "post_route_action"],
        "classifier_chain": ["deterministic_rule"],
        "post_classification_actions": [{"action_id": "custom_dispatch", "directive": "custom_dispatch", "route_paths": ["DIRECT_LOCKED"]}],
    }
    tpath = tmp_path / "taxonomy.json"
    ppath = tmp_path / "pipeline.json"
    tpath.write_text(json.dumps(taxonomy), encoding="utf-8")
    ppath.write_text(json.dumps(pipeline), encoding="utf-8")
    engine = TriageEngine(taxonomy_path=str(tpath), pipeline_path=str(ppath))
    env = engine.triage("MysteryAlert: boom", "INC-O")
    assert env.classification.candidates[0].problem_type == "custom_type"
    assert env.classification.core_fields["failure_domain"] == "custom"
    assert env.action_directive.directive == "custom_dispatch"