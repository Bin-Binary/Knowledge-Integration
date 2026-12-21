# infra/cybernetics/hooks/knowledge_gate.py
from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any, Dict, Iterator, List, Sequence, Tuple

from infra.cybernetics.admission import KnowledgeAdmission, reject_candidate
from infra.cybernetics.hooks.registry import (
    CyberneticCallContext,
    CyberneticHook,
    CyberneticHookRegistry,
)

logger = logging.getLogger(__name__)

NUMERIC_TOKEN_PATTERN = re.compile(r"[0-9]+(?:[.][0-9]+)?")
DEFAULT_MIN_FE_OVERLAP = 0.34
CANDIDATE_FIELDS = ("frame_name", "frame_elements", "lex_units")
GATE_CHECKS_KEY = "_knowledge_gate_checks"


def is_knowledge_candidate(obj: Any) -> bool:
    """鸭子类型识别候选知识资产：只认结构字段，禁止反向依赖知识组件模型"""
    return all(hasattr(obj, name) for name in CANDIDATE_FIELDS)


def core_fe_names(candidate: Any) -> set[str]:
    return {
        str(getattr(element, "name", "") or "")
        for element in (getattr(candidate, "frame_elements", ()) or ())
        if getattr(element, "is_core", False)
    }


def _frame_layer_text(candidate: Any) -> str:
    parts = [str(getattr(candidate, "definition", "") or "")]
    for element in getattr(candidate, "frame_elements", ()) or ():
        parts.append(str(getattr(element, "name", "") or ""))
        parts.append(str(getattr(element, "definition", "") or ""))
    return "\n".join(parts)


def _lex_units(obj: Any) -> set[str]:
    return {str(u) for u in (getattr(obj, "lex_units", ()) or ())}


def check_parameter_traceability(
    candidate: Any, evidence_text: str = ""
) -> Tuple[bool, str, Dict[str, Any]]:
    """参数密度校验：框架层出现的每个数值常量都必须能在证据切片中复核，杜绝凭记忆编造阈值"""
    tokens = NUMERIC_TOKEN_PATTERN.findall(_frame_layer_text(candidate))
    detail: Dict[str, Any] = {"numeric_tokens": len(tokens), "unique_tokens": len(set(tokens))}
    if not tokens:
        return True, "", detail

    info_ids = list(getattr(candidate, "source_info_ids", ()) or ())
    detail["source_info_ids"] = len(info_ids)
    if not evidence_text:
        if not info_ids:
            return (
                False,
                f"参数空洞：框架层含 {len(tokens)} 个数值常量却无任何证据切片指针",
                detail,
            )
        return True, "", detail

    untraceable = sorted({token for token in tokens if token not in evidence_text})
    detail["untraceable"] = untraceable
    if untraceable:
        return (
            False,
            f"参数不可执行：{len(untraceable)} 个数值常量在证据切片中查无出处 -> {untraceable[:5]}",
            detail,
        )
    return True, "", detail


def check_cross_frame_convergence(
    candidate: Any,
    verified_frames: Sequence[Any] = (),
    min_overlap: float = DEFAULT_MIN_FE_OVERLAP,
) -> Tuple[bool, str, Dict[str, Any]]:
    """跨框架收敛校验：与同场景既有已验证框架的 Core FE 必须收敛，否则判定为语义分裂"""
    candidate_fe = core_fe_names(candidate)
    candidate_lu = _lex_units(candidate)
    frame_name = str(getattr(candidate, "frame_name", "") or "")
    detail: Dict[str, Any] = {"min_overlap": min_overlap, "neighbors": []}
    if not candidate_fe:
        return False, "框架缺少 Core FE，无法与既有框架收敛", detail

    for frame in verified_frames or ():
        neighbor_name = str(getattr(frame, "frame_name", "") or "")
        if not neighbor_name or neighbor_name == frame_name:
            continue
        if not (candidate_lu & _lex_units(frame)):
            continue
        neighbor_fe = core_fe_names(frame)
        if not neighbor_fe:
            continue
        overlap = len(candidate_fe & neighbor_fe) / len(candidate_fe | neighbor_fe)
        detail["neighbors"].append(
            {"frame": neighbor_name, "core_fe_overlap": round(overlap, 4)}
        )
        if overlap < min_overlap:
            return (
                False,
                f"跨框架不收敛：与既有已验证框架 {neighbor_name} 共享激活词元，"
                f"但 Core FE 重合度仅 {overlap:.2f} < {min_overlap:.2f}，疑似同场景重复建框",
                detail,
            )
    return True, "", detail


@CyberneticHookRegistry.register("knowledge_gate")
class KnowledgeGateHook(CyberneticHook):
    """二阶闸门：候选知识资产晋升前必须同时通过参数可执行性与跨框架收敛双校验"""

    def __init__(self, min_fe_overlap: float = DEFAULT_MIN_FE_OVERLAP) -> None:
        self._min_fe_overlap = float(min_fe_overlap)

    @classmethod
    def _expand(cls, obj: Any) -> Iterator[Any]:
        if isinstance(obj, (list, tuple, set, frozenset)):
            for item in obj:
                yield from cls._expand(item)
            return
        frozen_state = getattr(obj, "resultant_state", None)
        if frozen_state is not None and is_knowledge_candidate(frozen_state):
            yield frozen_state
            return
        if is_knowledge_candidate(obj):
            yield obj

    @classmethod
    def find_candidates(cls, ctx: CyberneticCallContext) -> List[Any]:
        candidates: List[Any] = []
        for obj in (*ctx.args, *ctx.kwargs.values()):
            candidates.extend(cls._expand(obj))
        return candidates

    def before_call(self, ctx: CyberneticCallContext) -> None:
        candidates = self.find_candidates(ctx)
        if not candidates:
            return

        verified_frames = ctx.kwargs.get("verified_frames") or ()
        evidence_text = str(ctx.kwargs.get("evidence_text") or "")
        measured: List[Dict[str, Any]] = []

        for candidate in candidates:
            frame_name = str(getattr(candidate, "frame_name", "") or "")
            reasons: List[str] = []
            checks: Dict[str, Any] = {}

            passed, reason, detail = check_parameter_traceability(candidate, evidence_text)
            checks["parameter_traceability"] = detail
            if not passed:
                reasons.append(reason)

            passed, reason, detail = check_cross_frame_convergence(
                candidate, verified_frames, self._min_fe_overlap
            )
            checks["cross_frame_convergence"] = detail
            if not passed:
                reasons.append(reason)

            if reasons:
                verdict = reject_candidate(frame_name, reasons, checks)
                logger.warning(
                    "[Cybernetics:KnowledgeGate] 闸门拦截候选 %s | %s",
                    frame_name,
                    "；".join(reasons),
                )
                ctx.short_circuit = True
                ctx.short_circuit_value = verdict
                return
            measured.append(checks)

        ctx.control_meta[GATE_CHECKS_KEY] = measured[0]

    def after_call(self, ctx: CyberneticCallContext, result: Any) -> Any:
        checks = ctx.control_meta.get(GATE_CHECKS_KEY)
        if checks is None or not isinstance(result, KnowledgeAdmission) or not result.admitted:
            return result
        return replace(result, checks={**checks, **result.checks})