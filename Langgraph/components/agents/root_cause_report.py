# /components/agents/root_cause_report.py
"""根因定位渲染层：把 TriageEnvelope 不可变信封转为统一答复正文与推理轨迹。"""
from __future__ import annotations

import re
from typing import List, Sequence

from components.incident_triage import RoutePath, TriageEnvelope
from components.log_slicing import LogSlice
from schemas import AgentStep

MAX_SLICE_ANCHORS = 6
MAX_CANDIDATES = 5
MAX_AI_EVIDENCE = 4

_LEDGER_ENTRY_RE = re.compile(r"^\d+\.\s+\[首现 L\d+\]")
_LEADING_LABEL_RE = re.compile(r"^(?:【[^】]+】)+")
_SENTENCE_END_RE = re.compile(r"[。！？；\n]")


def _strip_label(text: str) -> str:
    """去掉模型自带的分段标签，避免渲染时出现「【根因】【根因】…」这类重复"""
    return _LEADING_LABEL_RE.sub("", text.strip()).strip()


def _one_sentence(text: str, limit: int = 160) -> str:
    """只取首句，超长时在分句处截断，保证【根因】【备注】各自一句话讲清因果"""
    body = _strip_label(text).replace("`", "").strip()
    body = _SENTENCE_END_RE.split(body)[0].strip(" ，,、-")
    if len(body) <= limit:
        return body
    head = body[:limit]
    cut = max(head.rfind("，"), head.rfind("、"), head.rfind(","))
    return (head[:cut] if cut > 0 else head).rstrip(" ，,、") + "…"


_ROUTE_LABELS = {
    RoutePath.DIRECT_LOCKED: "单一高区分度指纹直接锁定",
    RoutePath.CASCADE_CANDIDATES: "多类级联候选（已按因果边剪枝）",
    RoutePath.COOCCURRENCE_FALLBACK: "弱词共现软诊断",
    RoutePath.UNKNOWN_NEEDS_AI: "指纹未命中，转 AI 聚类并拟议新规则",
}


def _section_classification(envelope: TriageEnvelope) -> List[str]:
    outcome = envelope.classification
    if outcome is None:
        return ["- 分类链未产出结果，请确认日志包含可识别的故障指纹。"]
    label = _ROUTE_LABELS.get(outcome.route_path, "")
    lines = [f"- 定界路径: `{outcome.route_path.value}`（{label}）"]
    if outcome.rationale:
        lines.append(f"- 判定依据: {outcome.rationale}")
    primary = outcome.primary
    if primary is not None:
        lines.append(
            f"- 首要根因: `{primary.problem_type}`（{primary.category}，"
            f"置信度 {primary.confidence:.2f}，首现 L{primary.first_seen_line}）"
        )
        lines.extend(f"  - 证据: `{item[:160]}`" for item in primary.evidence_lines[:3])
    if outcome.core_fields:
        slots = " | ".join(f"{key}={value}" for key, value in outcome.core_fields.items())
        lines.append(f"- 核心槽位: {slots}")
    pruned = envelope.diagnostics.get("pruned_downstream_types")
    if pruned:
        lines.append(f"- 因果剪枝下游: {', '.join(str(item) for item in pruned)}")
    if outcome.unknown_fragments:
        lines.append(f"- 未识别片段: {len(outcome.unknown_fragments)} 条（已交由演进链拟议新规则）")
    return lines


def _section_candidates(envelope: TriageEnvelope) -> List[str]:
    outcome = envelope.classification
    if outcome is None or len(outcome.candidates) <= 1:
        return []
    lines = ["\n## 候选清单（按首次出现排序）"]
    for rank, item in enumerate(outcome.candidates[:MAX_CANDIDATES], 1):
        lines.append(
            f"{rank}. `{item.problem_type}`（{item.category}）L{item.first_seen_line} "
            f"置信度 {item.confidence:.2f}"
        )
    return lines


def _ledger_entries(slices: Sequence[LogSlice], limit: int = MAX_AI_EVIDENCE) -> List[str]:
    """从切片台账中取 L4 签名时间线首几条，作为 AI 未显式引用时的证据兜底"""
    for item in slices:
        if not item.anchor.startswith("spec_summary"):
            continue
        hits = [ln.strip() for ln in item.text.splitlines() if _LEDGER_ENTRY_RE.match(ln.strip())]
        if hits:
            return hits[:limit]
    return []


def _section_ai_fallback(envelope: TriageEnvelope, slices: Sequence[LogSlice]) -> List[str]:
    """AI 话术兜底：命中与未命中路径统一走三段式，AI 缺席或未给根因时返回空以便回退"""
    outcome = envelope.classification
    proposal = envelope.diagnostics.get("llm_proposal")
    if outcome is None or not isinstance(proposal, dict) or not proposal:
        return []

    root = _one_sentence(str(proposal.get("root_cause") or proposal.get("summary") or ""))
    if not root:
        return []
    lines = [f"- 【根因】{root}"]

    evidence = [_strip_label(str(item)) for item in (proposal.get("evidence_slices") or []) if str(item).strip()]
    evidence = evidence[:MAX_AI_EVIDENCE] or _ledger_entries(slices)
    lines.append("- 【日志切片】" + ("AI 未显式引用切片" if not evidence else ""))
    lines.extend(f"  - `{item[:200]}`" for item in evidence)

    notes = _one_sentence(str(proposal.get("notes") or ""))
    lines.append(f"- 【备注】{notes or '无'}")
    return lines


def _section_directive(envelope: TriageEnvelope) -> List[str]:
    directive = envelope.action_directive
    if directive is None:
        return []
    rule = f"（命中规则 `{directive.matched_action_id}`）" if directive.matched_action_id else ""
    review = "需人工复核" if directive.requires_human_review else "无需人工复核"
    card = f"，复核卡片 `{directive.human_review_card_id}`" if directive.human_review_card_id else ""
    lines = ["\n## 处置指令", f"- 指令: `{directive.directive}`{rule}", f"- 复核要求: {review}{card}"]
    if directive.notes:
        lines.append(f"- 备注: {directive.notes}")
    return lines


def _section_knowledge(envelope: TriageEnvelope) -> List[str]:
    if not envelope.repair_suggestions:
        return []
    lines = ["\n## 知识底座召回"]
    for suggestion in envelope.repair_suggestions:
        lines.append(f"- `{suggestion.problem_type}`: {suggestion.summary or '未提供摘要'}")
        for solution in suggestion.solutions[:3]:
            lines.append(f"  - [{solution.solution_id}] {solution.title or solution.content[:120]}")
        if not suggestion.solutions:
            lines.append("  - 未命中历史根因卡片，可沉淀为新框架")
    return lines


def _section_evolution(envelope: TriageEnvelope) -> List[str]:
    proposal_id = envelope.diagnostics.get("inbox_proposal_id")
    if not proposal_id:
        return []
    lines = ["\n## 演进拟议", f"- 草稿已落盘: `{proposal_id}`"]
    task_id = envelope.diagnostics.get("verification_task_id")
    if task_id:
        lines.append(f"- 待实战校验任务: `{task_id}`")
    return lines


def _section_slices(slices: Sequence[LogSlice]) -> List[str]:
    if not slices:
        return []
    lines = ["\n## 日志切片锚点"]
    lines.extend(f"- `{item.anchor}`" for item in slices[:MAX_SLICE_ANCHORS])
    if len(slices) > MAX_SLICE_ANCHORS:
        lines.append(f"- ... 其余 {len(slices) - MAX_SLICE_ANCHORS} 个切片已省略")
    return lines


def _section_trace(envelope: TriageEnvelope) -> List[str]:
    if not envelope.stage_trace:
        return []
    return ["\n## 诊断轨迹", "- " + " -> ".join(envelope.stage_trace)]


def render_answer(envelope: TriageEnvelope, slices: Sequence[LogSlice]) -> str:
    """渲染面向用户的结论正文：有 AI 提案时只留三段式，AI 缺席才回退确定性结论"""
    ai_section = _section_ai_fallback(envelope, slices)
    if ai_section:
        return "\n".join(ai_section).lstrip("\n")
    sections = (
        _section_classification(envelope),
        _section_candidates(envelope),
        _section_directive(envelope),
        _section_knowledge(envelope),
        _section_evolution(envelope),
        _section_slices(slices),
        _section_trace(envelope),
    )
    lines: List[str] = ["## 根因定位结论"]
    for section in sections:
        lines.extend(section)
    return "\n".join(lines)


def build_steps(envelope: TriageEnvelope) -> List[AgentStep]:
    """把诊断流水线轨迹转换为统一的 Thought / Action / Observation 步骤"""
    steps = [
        AgentStep(step_index=index, thought=f"执行诊断阶段 {stage_id}", action=stage_id)
        for index, stage_id in enumerate(envelope.stage_trace, 1)
    ]
    outcome = envelope.classification
    if outcome is not None and outcome.primary is not None:
        primary = outcome.primary
        steps.append(
            AgentStep(
                step_index=len(steps) + 1,
                thought="汇总定界结论",
                action="classify",
                observation=f"{outcome.route_path.value} -> {primary.problem_type} "
                f"(conf={primary.confidence:.2f})",
            )
        )
    if envelope.action_directive is not None:
        steps.append(
            AgentStep(
                step_index=len(steps) + 1,
                thought="生成下游处置指令",
                action="direct",
                observation=envelope.action_directive.directive,
            )
        )
    return steps
    
