# /components/internal_knowledge/storage/framenet_seeder.py
"""本地 framenet_v17 语料只读懒加载适配层（NLTK 延迟导入，语料缺失时静默降级）。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from components.internal_knowledge.config import (
    bind_nltk_data_path,
    load_frame_knowledge_config,
)
from components.internal_knowledge.schemas.frame import (
    FRAME_NAME_PATTERN,
    MIN_LEX_UNITS_FOR_LEXICAL,
    SEED_SOURCE_ID,
    FrameDefinition,
    FrameElement,
    FrameOutgoingRelation,
    FrameRelationType,
)

NLTK_CORPUS_NAME = "framenet_v17"
CORE_TYPE_VALUE = "Core"
SOURCE_ATTRIBUTE_SUPER = "super"
SOURCE_ATTRIBUTE_SUB = "sub"

_FRAME_NAME_RE = re.compile(FRAME_NAME_PATTERN)
_XML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_NON_LETTER_RE = re.compile(r"[^a-z]")


def _normalize_relation_key(name: str) -> str:
    """把 NLTK 关系类型名归一化为小写纯字母键（Perspective_on -> perspectiveon）"""
    return _NON_LETTER_RE.sub("", (name or "").casefold())


FRAMENET_RELATION_MAP: Dict[str, FrameRelationType] = {
    _normalize_relation_key("Inheritance"): FrameRelationType.INHERITANCE,
    _normalize_relation_key("Using"): FrameRelationType.USING,
    _normalize_relation_key("Subframe"): FrameRelationType.SUBFRAME,
    _normalize_relation_key("Precedes"): FrameRelationType.PRECEDES,
    _normalize_relation_key("Perspective_on"): FrameRelationType.PERSPECTIVE_ON,
    _normalize_relation_key("Causative_of"): FrameRelationType.CAUSATIVE_OF,
    _normalize_relation_key("Inchoative_of"): FrameRelationType.INCHOATIVE_OF,
    _normalize_relation_key("See_also"): FrameRelationType.SEE_ALSO,
}

RELATION_SOURCE_ATTRIBUTES: Dict[str, str] = {
    _normalize_relation_key("Inheritance"): SOURCE_ATTRIBUTE_SUB,
    _normalize_relation_key("Subframe"): SOURCE_ATTRIBUTE_SUB,
}


def _clean_text(raw: Optional[str]) -> str:
    """清洗定义文本中的 XML 标签残留并折叠空白"""
    if not raw:
        return ""
    return _WHITESPACE_RE.sub(" ", _XML_TAG_RE.sub(" ", raw)).strip()


def _load_native_frame(frame_name: str) -> Optional[Any]:
    """延迟导入 NLTK 并按名取框架；语料未下载或名称不存在时返回 None"""
    try:
        from nltk.corpus import framenet as fn
    except ImportError:
        return None
    bind_nltk_data_path(load_frame_knowledge_config().storage.nltk_data_dir)
    try:
        return fn.frame_by_name(frame_name)
    except (LookupError, OSError, ValueError, AttributeError):
        return None


def _extract_frame_elements(frame: Any) -> List[FrameElement]:
    elements: List[FrameElement] = []
    for fe in getattr(frame, "FE", None) or []:
        name = getattr(fe, "name", "") or ""
        if not _FRAME_NAME_RE.match(name):
            continue
        definition = _clean_text(getattr(fe, "definition", "")) or name
        core_type = getattr(fe, "coreType", "") or ""
        elements.append(
            FrameElement(name=name, definition=definition, is_core=core_type == CORE_TYPE_VALUE)
        )
    return elements


def _extract_lex_units(frame: Any) -> List[str]:
    source = getattr(frame, "lexUnit", None) or []
    items = source.values() if isinstance(source, dict) else source
    return [lu.name for lu in items if getattr(lu, "name", None)]


def _relation_endpoints(relation: Any, key: str) -> Optional[tuple]:
    super_name = getattr(relation, "superFrameName", None)
    sub_name = getattr(relation, "subFrameName", None)
    if not super_name or not sub_name:
        return None
    if RELATION_SOURCE_ATTRIBUTES.get(key) == SOURCE_ATTRIBUTE_SUB:
        return sub_name, super_name
    return super_name, sub_name


def _extract_relations(frame: Any) -> List[FrameOutgoingRelation]:
    """仅映射本框架作为主动源端的正向关系，忽略反向被动标签"""
    relations: List[FrameOutgoingRelation] = []
    for relation in getattr(frame, "frameRelations", None) or []:
        type_name = getattr(getattr(relation, "type", None), "name", "") or ""
        key = _normalize_relation_key(type_name)
        relation_type = FRAMENET_RELATION_MAP.get(key)
        if relation_type is None:
            continue
        endpoints = _relation_endpoints(relation, key)
        if endpoints is None or endpoints[0] != frame.name:
            continue
        target = endpoints[1]
        if not _FRAME_NAME_RE.match(target):
            continue
        relations.append(FrameOutgoingRelation(relation_type=relation_type, target_frame=target))
    return relations


def materialize_native_frame(frame_name: str) -> Optional[FrameDefinition]:
    """把本地 framenet_v17 原生框架物化为 FrameDefinition；不可用或不合规时返回 None"""
    if not _FRAME_NAME_RE.match(frame_name or ""):
        return None
    frame = _load_native_frame(frame_name)
    if frame is None:
        return None
    elements = _extract_frame_elements(frame)
    if not any(element.is_core for element in elements):
        return None
    lex_units = _extract_lex_units(frame)
    return FrameDefinition(
        frame_name=frame_name,
        definition=_clean_text(getattr(frame, "definition", "")) or frame_name,
        is_lexical=len(lex_units) >= MIN_LEX_UNITS_FOR_LEXICAL,
        status="verified",
        frame_elements=elements,
        lex_units=lex_units,
        relations=_extract_relations(frame),
        source_info_ids=[SEED_SOURCE_ID],
    )

def search_native_frames(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """按词元或框架名关键词检索本地 framenet_v17 候选框架（不直接落库）"""
    q = (query or "").strip()
    if not q:
        return []
    try:
        from nltk.corpus import framenet as fn
    except ImportError:
        return []
    bind_nltk_data_path(load_frame_knowledge_config().storage.nltk_data_dir)
    try:
        matched: Dict[str, Any] = {}
        # 1. 匹配框架名（如 "create" 命中 Creating, Intentionally_create）
        for f in fn.frames(rf"(?i){re.escape(q)}"):
            matched[f.name] = f
        # 2. 匹配词元（如 "create" 命中包含 create.v / creation.n 的框架）
        for f in fn.frames_by_lemma(rf"(?i)^{re.escape(q)}\."):
            matched.setdefault(f.name, f)
    except (LookupError, OSError, ValueError, AttributeError):
        return []

    results = []
    for name, f in list(matched.items())[:limit]:
        results.append({
            "frame_name": name,
            "definition": _clean_text(getattr(f, "definition", ""))[:160],
            "lex_units_sample": _extract_lex_units(f)[:5],
        })
    return results
