"""LLM clustering strategy: only acts on UNKNOWN_NEEDS_AI and proposes new fingerprints."""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from ..contracts import ClassificationOutcome, RoutePath, TriageEnvelope
from ..registry import ClassifierStrategyRegistry
from ..taxonomy import FaultTaxonomyConfig

_SYSTEM_PROMPT = (
    "你是构建故障聚类助手。输入是日志切片层产出的结构化台账：L0/L3 量化画像、"
    "L2 环境依赖基线、L4 错误签名时间线（首条即首要嫌疑根因）。\n"
    "请据此给出三段式结论，并输出 JSON:\n"
    '  {"root_cause": "【根因】一句话讲清因果链（机制 -> 后果），不罗列细节、不列证据",\n'
    '   "evidence_slices": ["【日志切片】支撑根因的切片锚点或关键行，如 L160-L161(x6) 签名"],\n'
    '   "notes": "【备注】一句话说明不确定点或下一步动作",\n'
    '   "proposal_type": "append_pattern | new_problem_type",\n'
    '   "problem_type": "目标大类名称(小写蛇形)",\n'
    '   "category": "build | test | env | runtime",\n'
    '   "patterns": ["可编译的高区分度正则"],\n'
    '   "core_fields": {"conflict_type": "...", "target_component": "..."},\n'
    '   "summary": "框架定义摘要（可选，缺省取 root_cause）"}\n'
    "若日志匹配已有大类的扩展场景，使用 append_pattern；若属于全新大类，使用 new_problem_type。"
)


_NARRATIVE_PROMPT = (
    "你是构建故障诊断话术助手。确定性引擎已命中故障大类，但同一大类下每次故障的具体"
    "日志内容、触发位置与级联表现都不相同，禁止套用固定模板。\n"
    "输入包含：命中大类与置信度、命中证据行、以及切片层结构化台账（L0/L3 量化画像、"
    "L2 环境依赖基线、L4 错误签名时间线，首条即首要嫌疑根因）。\n"
    "请结合本次日志的具体内容，给出三段式结论，并输出 JSON:\n"
    '  {"root_cause": "【根因】一句话讲清本次故障的因果链（机制 -> 后果），必须引用具体组件与错误",\n'
    '   "evidence_slices": ["【日志切片】本次日志中支撑该结论的关键行或签名锚点"],\n'
    '   "notes": "【备注】一句话给出处置建议或不确定点",\n'
    '   "core_fields": {"target_component": "...", "conflict_type": "..."}}\n'
    "命中路径无需拟议新指纹，patterns 留空；正文一律使用中文大类名，不得出现 artifact_missing 一类英文枚举。"
)


class _LLMProposalSchema(BaseModel):
    model_config = {"extra": "ignore"}

    root_cause: str = Field(default="")
    evidence_slices: List[str] = Field(default_factory=list)
    notes: str = Field(default="")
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

    def _invoke(self, messages: List[Dict[str, str]], user_content: str, prompt: str) -> Any:
        """三态适配：仓库统一 StructuredLLM 协议 -> 轻量结构化 JSON 桩 -> LangChain 原生模型"""
        structured = getattr(self._llm, "generate_structured", None)
        if callable(structured):
            return _run_async(structured(messages, _LLMProposalSchema))
        legacy = getattr(self._llm, "generate_structured_json", None)
        if callable(legacy):
            return legacy(prompt, user_content)
        raw_model = getattr(self._llm, "chat_model", self._llm)
        method = getattr(self._llm, "method", None)
        build_kw: Dict[str, Any] = {"method": method} if method is not None else {}
        return _run_async(raw_model.with_structured_output(_LLMProposalSchema, **build_kw).ainvoke(messages))

    def _build_user_content(self, envelope: TriageEnvelope, outcome: ClassificationOutcome) -> str:
        """把切片台账作为主输入；命中路径额外注入确定性结论，供 AI 组织本次话术

        台账摘要含 L0/L3 量化画像、L2 环境依赖基线、L4 错误签名时间线（首条即首要嫌疑），
        信息密度远高于裸行，是 AI 给出可靠根因的主要依据。
        """
        digest = str(envelope.diagnostics.get("ledger_digest") or "").strip()
        if outcome.route_path is RoutePath.UNKNOWN_NEEDS_AI:
            return digest or "\n".join(outcome.unknown_fragments) or envelope.raw_log[:4000]
        return f"{self._hit_header(outcome)}\n\n日志切片台账:\n{digest or envelope.raw_log[:4000]}"

    def _zh(self, problem_type: str) -> str:
        """大类英文标识转中文名，避免 AI 话术直接吐 artifact_missing 这类内部枚举"""
        for item in getattr(self._taxonomy, "problem_types", []):
            if item.problem_type == problem_type:
                return item.description.split("（")[0] or problem_type
        return problem_type

    def _hit_header(self, outcome: ClassificationOutcome) -> str:
        """命中路径的确定性结论摘要：大类 / 置信度 / 首现位置 / 证据 / 候选"""
        primary = outcome.primary
        if primary is None:
            return f"定界路径: {outcome.route_path.value}"
        evidence = "\n".join(f"- {line[:200]}" for line in primary.evidence_lines[:3])
        header = (
            f"定界路径: {outcome.route_path.value}\n"
            f"命中大类: {self._zh(primary.problem_type)}（{primary.category}，"
            f"置信度 {primary.confidence:.2f}，首现 L{primary.first_seen_line}）\n"
            f"命中证据:\n{evidence}"
        )
        others = [item for item in outcome.candidates if item is not primary][:3]
        if others:
            header += "\n其他候选: " + " | ".join(
                f"{self._zh(item.problem_type)}(L{item.first_seen_line}, conf={item.confidence:.2f})" for item in others
            )
        return header

    def classify(self, envelope: TriageEnvelope) -> TriageEnvelope:
        """所有路径都由 AI 组织话术：命中路径只出结论，未命中路径额外拟议新指纹"""
        outcome = envelope.classification
        if outcome is None:
            return envelope
        if self._llm is None:
            return envelope.with_diagnostic("llm_clustering", "skipped: no client")
        unknown = outcome.route_path is RoutePath.UNKNOWN_NEEDS_AI
        prompt = _SYSTEM_PROMPT if unknown else _NARRATIVE_PROMPT
        user_content = self._build_user_content(envelope, outcome)
        if unknown and self._taxonomy is not None:
            known = ", ".join(item.problem_type for item in self._taxonomy.problem_types)
            user_content = f"已有大类: {known}\n\n日志切片:\n{user_content}"
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_content},
        ]
        try:
            result = self._invoke(messages, user_content, prompt)
        except Exception as exc:
            return envelope.with_diagnostic("llm_clustering", f"error: {exc}")
        proposal = result.model_dump() if isinstance(result, BaseModel) else result if isinstance(result, dict) else {}
        if not unknown:
            proposal = {key: value for key, value in proposal.items() if key != "patterns"}
        return envelope.with_diagnostic("llm_proposal", proposal)