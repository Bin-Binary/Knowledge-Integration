"""Self-contained incident triage domain package (zero coupling with host systems)."""

from .contracts import (
    ClassificationOutcome,
    DownstreamActionDirective,
    FaultInstance,
    KnowledgeBridgeProtocol,
    KnowledgeSolution,
    RepairSuggestion,
    RootCauseCandidate,
    RoutePath,
    TriageEnvelope,
    TriageImmutableModel,
    TriageLLMProtocol,
)
from .bridges import FrameVaultBridge, frame_name_of
from .engine import TriageEngine, default_config_dir
from .pipeline_config import ActionRule, PipelineConfig, load_pipeline, load_taxonomy
from .registry import ClassifierStrategyRegistry, PluginRegistry, TriageStageRegistry
from .taxonomy import (
    CooccurrenceRoute,
    ConvergenceRule,
    FaultTaxonomyConfig,
    ProblemTypeDefinition,
)

__all__ = [
    "ActionRule",
    "ClassificationOutcome",
    "ClassifierStrategyRegistry",
    "CooccurrenceRoute",
    "ConvergenceRule",
    "DownstreamActionDirective",
    "FaultInstance",
    "FaultTaxonomyConfig",
    "FrameVaultBridge",
    "KnowledgeBridgeProtocol",
    "KnowledgeSolution",
    "PipelineConfig",
    "PluginRegistry",
    "ProblemTypeDefinition",
    "RepairSuggestion",
    "RootCauseCandidate",
    "RoutePath",
    "TriageEngine",
    "TriageEnvelope",
    "TriageImmutableModel",
    "TriageLLMProtocol",
    "TriageStageRegistry",
    "default_config_dir",
    "frame_name_of",
    "load_pipeline",
    "load_taxonomy",
]