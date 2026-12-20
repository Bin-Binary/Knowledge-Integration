# /components/incident_triage/bridges/frame_vault_bridge.py
"""统一桥接：日志根因定位与框架知识底座的唯一对接点（双协议实现，零私有存储）。"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from components.internal_knowledge.schemas import (
    FrameDefinition,
    FrameElement,
    Information,
    SourceScheme,
    SourceURI,
)
from components.internal_knowledge.schemas.frame import MIN_LEX_UNITS_FOR_LEXICAL
from components.internal_knowledge.utils import generate_info_id

from ..contracts import KnowledgeSolution

logger = logging.getLogger(__name__)

CARD_TOPIC = "incident_triage_debug_card"
EVIDENCE_TOPIC = "incident_triage_unknown_fragments"
EVIDENCE_LOCATION = "incident-triage/window"
DEFAULT_FE_NAME = "Failure_signature"
DEFAULT_FE_DEFINITION = "触发该故障的日志关键特征"
DEFAULT_DEFINITION = "自动演进拟议的故障场景草稿，等待人工与沙盒验真"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def frame_name_of(problem_type: str) -> str:
    """把 problem_type（小写蛇形）规范化为 FrameDefinition 要求的首字母大写蛇形"""
    token = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in (problem_type or "").strip())
    token = token.strip("_") or "Unknown_fault"
    return token[0].upper() + token[1:]


def _fe_name(key: str) -> str:
    token = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in str(key or ""))
    token = token.strip("_") or DEFAULT_FE_NAME
    return token[0].upper() + token[1:]


class FrameVaultBridge:
    """同时实现 KnowledgeBridgeProtocol 与 TriageEvolutionBridgeProtocol"""

    def __init__(self, knowledge_engine: Any) -> None:
        self._engine = knowledge_engine

    def _save_evidence(self, topic: str, content: str) -> str:
        """证据切片落盘：优先复用知识底座统一写入口，缺失时退回存储层原子写入"""
        saver = getattr(self._engine, "save_information", None)
        if callable(saver):
            return str(saver(topic, content))
        info = Information(
            info_id=generate_info_id(
                SourceURI(scheme=SourceScheme.CHAT, location=EVIDENCE_LOCATION, anchor=_now_iso()),
                slice_identity=topic,
                fallback_content=content,
            ),
            information=content,
            topic=topic,
        )
        storage = getattr(self._engine, "storage", None)
        if storage is None:
            raise RuntimeError("知识底座未装配存储层，无法落盘证据切片")
        storage.save_informations([info])
        return info.info_id

    def _frame_exists(self, frame_name: str) -> bool:
        view = self._engine.inspect_frame(frame_name)
        return getattr(view, "frame", None) is not None

    def search_solutions(self, query: str, limit: int = 3) -> Sequence[KnowledgeSolution]:
        """检索故障框架并惰性水合其关联历史根因卡片正文"""
        keyword = (query or "").strip()
        if not keyword:
            return []
        catalog = self._engine.search_catalog(keyword, top_k=max(1, int(limit)))
        if not catalog:
            catalog = self._token_catalog(keyword, limit)
        solutions: List[KnowledgeSolution] = []
        for index, entry in enumerate(catalog):
            name = str(entry.get("frame_name") or "")
            view = self._engine.inspect_frame(name)
            frame = getattr(view, "frame", None)
            if frame is None:
                continue
            content = self._engine.load_contents(frame.source_info_ids) if frame.source_info_ids else ""
            solutions.append(
                KnowledgeSolution(
                    solution_id=name,
                    title=frame.definition[:80],
                    content=content or frame.definition,
                    score=max(0.0, 1.0 - index * 0.1),
                )
            )
        return solutions

    def _token_catalog(self, keyword: str, limit: int) -> List[Dict[str, Any]]:
        """模板化查询串整体无命中时按词元逐项召回并去重（适配 kb_query_template 拼接串）"""
        merged: Dict[str, Dict[str, Any]] = {}
        for token in keyword.replace("=", " ").split():
            for entry in self._engine.search_catalog(token, top_k=max(1, int(limit))):
                merged.setdefault(str(entry.get("frame_name")), entry)
        return list(merged.values())[: max(1, int(limit))]

    def save_debug_card(self, payload: Dict[str, Any]) -> str:
        """人工复核卡快照封装为 Information 卡片留存证据"""
        return self._save_evidence(CARD_TOPIC, json.dumps(payload, ensure_ascii=False, indent=2))

    def _build_draft(self, proposal: Dict[str, Any], info_id: str) -> FrameDefinition:
        problem_type = str(proposal.get("problem_type") or "unknown")
        core_fields = proposal.get("core_fields") or {}
        elements = [
            FrameElement(name=_fe_name(key), definition=str(value) or DEFAULT_FE_DEFINITION, is_core=True)
            for key, value in core_fields.items()
        ] or [FrameElement(name=DEFAULT_FE_NAME, definition=DEFAULT_FE_DEFINITION, is_core=True)]
        lex_units = [str(item) for item in proposal.get("patterns") or []]
        return FrameDefinition(
            frame_name=frame_name_of(problem_type),
            definition=str(proposal.get("summary") or DEFAULT_DEFINITION),
            is_lexical=len(set(lex_units)) >= MIN_LEX_UNITS_FOR_LEXICAL,
            status="draft",
            frame_elements=elements,
            lex_units=lex_units,
            source_info_ids=[info_id],
        )

    def _persist_draft(self, frame: FrameDefinition) -> None:
        storage = getattr(self._engine, "storage", None)
        if storage is None:
            raise RuntimeError("知识底座未装配存储层，无法落盘草稿框架")
        try:
            storage.create_frame(frame)
        except FileExistsError:
            storage.enrich_frame(
                frame.frame_name,
                new_lex_units=frame.lex_units,
                new_info_ids=frame.source_info_ids,
            )

    def emit_debug_proposal(self, payload: Dict[str, Any]) -> str:
        """未命中兜底：证据切片落盘 + 草稿框架新建或指纹原地扩充"""
        proposal: Dict[str, Any] = payload.get("llm_proposal") or {}
        problem_type = str(proposal.get("problem_type") or "unknown")
        patterns = [str(item) for item in proposal.get("patterns") or []]
        fragments = [str(item) for item in payload.get("unknown_fragments") or []]
        content = "\n".join(fragments).strip() or json.dumps(payload, ensure_ascii=False)
        info_id = self._save_evidence(EVIDENCE_TOPIC, content)
        signature = hashlib.md5("".join(patterns[0].split()).lower().encode("utf-8")).hexdigest()[:6]
        proposal_id = f"{problem_type}__{signature}"
        frame_name = frame_name_of(problem_type)
        is_append = str(proposal.get("proposal_type") or "append_pattern") == "append_pattern"
        if is_append and self._frame_exists(frame_name):
            self._engine.enrich_frame(frame_name, new_lex_units=patterns, new_info_ids=[info_id])
            return proposal_id
        self._persist_draft(self._build_draft(proposal, info_id))
        return proposal_id

    def delegate_verification(self, proposal_id: str, problem_context: Dict[str, Any]) -> str:
        """生命周期 2：派发验真任务；已验真通过则把草稿框架升级为 verified"""
        frame_name = frame_name_of(
            str(problem_context.get("frame_name") or problem_context.get("problem_type") or proposal_id.split("__")[0])
        )
        promoter = getattr(self._engine, "promote_frame", None)
        if problem_context.get("verified") is True and callable(promoter):
            try:
                promoter(frame_name)
            except Exception as exc:
                logger.warning("[FrameVaultBridge] 草稿升级失败 %s: %s", frame_name, exc)
        return f"VERIFY-{proposal_id}-{_now_iso()}"