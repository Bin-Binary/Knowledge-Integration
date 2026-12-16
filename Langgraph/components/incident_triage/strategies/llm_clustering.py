"""LLM clustering strategy: only acts on UNKNOWN_NEEDS_AI and proposes new fingerprints."""

from __future__ import annotations

from typing import Any, Dict

from ..contracts import RoutePath, TriageEnvelope
from ..registry import ClassifierStrategyRegistry

_SYSTEM_PROMPT = (
    "你是构建故障聚类助手。请基于给定日志提出一个新故障大类，"
    "输出 JSON: {\"problem_type\": str, \"patterns\": [str], \"summary\": str}。"
    "patterns 必须是可编译的正则，且具备高区分度。"
)


@ClassifierStrategyRegistry.register("llm_clustering", description="UNKNOWN 时调用结构化 LLM 拟议新指纹")
class LLMClusteringStrategy:
    strategy_id = "llm_clustering"

    def __init__(self, llm_client: Any = None) -> None:
        self._llm = llm_client

    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope:
        outcome = envelope.classification
        if outcome is None or outcome.route_path is not RoutePath.UNKNOWN_NEEDS_AI:
            return envelope
        if self._llm is None:
            return envelope.with_diagnostic("llm_clustering", "skipped: no client")
        proposal: Dict[str, Any] = self._llm.generate_structured_json(_SYSTEM_PROMPT, envelope.raw_log)
        return envelope.with_diagnostic("llm_proposal", proposal)