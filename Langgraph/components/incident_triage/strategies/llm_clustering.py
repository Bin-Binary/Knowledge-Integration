"""LLM clustering strategy: only acts on UNKNOWN_NEEDS_AI and proposes new fingerprints."""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from ..contracts import RoutePath, TriageEnvelope
from ..registry import ClassifierStrategyRegistry
from ..taxonomy import FaultTaxonomyConfig

_SYSTEM_PROMPT = (
    "你是构建故障聚类助手。基于给定日志切片与现有故障大类列表，提出一个指纹补充方案。\n"
    "输出 JSON:\n"
    '  {"proposal_type": "append_pattern | new_problem_type",\n'
    '   "problem_type": "目标大类名称(小写蛇形)",\n'
    '   "category": "build | test | env | runtime",\n'
    '   "patterns": ["可编译的高区分度正则"],\n'
    '   "core_fields": {"conflict_type": "...", "target_component": "..."},\n'
    '   "summary": "根因简述"}\n'
    "若日志匹配已有大类的扩展场景，使用 append_pattern；若属于全新大类，使用 new_problem_type。"
)


class _LLMProposalSchema(BaseModel):
    model_config = {"extra": "ignore"}

    proposal_type: str = Field(default="append_pattern")
    problem_type: str = Field(default="")
    category: str = Field(default="build")
    patterns: List[str] = Field(default_factory=list)
    core_fields: Dict[str, str] = Field(default_factory=dict)
    summary: str = Field(default="")


def _run_async(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    result: List[Any] = []

    def _runner() -> None:
        loop = asyncio.new_event_loop()
        try:
            result.append(loop.run_until_complete(coro))
        finally:
            loop.close()

    t = threading.Thread(target=_runner)
    t.start()
    t.join()
    return result[0] if result else None


@ClassifierStrategyRegistry.register("llm_clustering", description="UNKNOWN 时调用结构化 LLM 拟议新指纹")
class LLMClusteringStrategy:
    strategy_id = "llm_clustering"

    def __init__(self, llm_client: Any = None, taxonomy: Optional[FaultTaxonomyConfig] = None) -> None:
        self._llm = llm_client
        self._taxonomy = taxonomy

    def _invoke(self, messages: List[Dict[str, str]], user_content: str) -> Any:
        """三态适配：仓库统一 StructuredLLM 协议 -> 轻量结构化 JSON 桩 -> LangChain 原生模型"""
        structured = getattr(self._llm, "generate_structured", None)
        if callable(structured):
            return _run_async(structured(messages, _LLMProposalSchema))
        legacy = getattr(self._llm, "generate_structured_json", None)
        if callable(legacy):
            return legacy(_SYSTEM_PROMPT, user_content)
        raw_model = getattr(self._llm, "chat_model", self._llm)
        method = getattr(self._llm, "method", None)
        build_kw: Dict[str, Any] = {"method": method} if method is not None else {}
        return _run_async(raw_model.with_structured_output(_LLMProposalSchema, **build_kw).ainvoke(messages))

    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope:
        outcome = envelope.classification
        if outcome is None or outcome.route_path is not RoutePath.UNKNOWN_NEEDS_AI:
            return envelope
        if self._llm is None:
            return envelope.with_diagnostic("llm_clustering", "skipped: no client")
        user_content = "\n".join(outcome.unknown_fragments) if outcome.unknown_fragments else envelope.raw_log[:4000]
        if self._taxonomy is not None:
            known = ", ".join(item.problem_type for item in self._taxonomy.problem_types)
            user_content = f"已有大类: {known}\n\n日志切片:\n{user_content}"
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        try:
            result = self._invoke(messages, user_content)
        except Exception as exc:
            return envelope.with_diagnostic("llm_clustering", f"error: {exc}")
        proposal = result.model_dump() if isinstance(result, BaseModel) else result if isinstance(result, dict) else {}
        return envelope.with_diagnostic("llm_proposal", proposal)
