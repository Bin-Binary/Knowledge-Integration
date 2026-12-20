"""可插拔激活流水线：NORMALIZE / CONVERGE / RENDER 三槽位 + 静态认知前缀编译门面。"""
from components.internal_knowledge.activation.models import (
    ActivationResult,
    NormalizedQuery,
    ScoredFrameEntry,
)
from components.internal_knowledge.activation.prefix_compiler import PrefixCompiler
from components.internal_knowledge.activation.registry import (
    ActivationPluginRegistry,
    ActivationStage,
)

__all__ = [
    "ActivationPluginRegistry",
    "ActivationResult",
    "ActivationStage",
    "NormalizedQuery",
    "PrefixCompiler",
    "ScoredFrameEntry",
]