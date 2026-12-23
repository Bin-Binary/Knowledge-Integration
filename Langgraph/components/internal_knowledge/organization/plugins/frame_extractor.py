# /components/internal_knowledge/organization/plugins/frame_extractor.py
"""单步框架抽取器：嵌入《FrameNet II》第 2 章拆分/合并准则，支持切片提炼与自然语言建框。"""
from __future__ import annotations

import asyncio
import inspect
import logging
import re
from typing import Any, Dict, List, Literal, Optional, Sequence

from pydantic import Field

from components.internal_knowledge.organization.registry import OrgStage, OrganizationPluginRegistry
from components.internal_knowledge.schemas.frame import (
    FrameDefinition,
    FrameElement,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.schemas.information import Information
from protocols.llm import StructuredLLMProtocol
from schemas.base import LLMOutputSchema

logger = logging.getLogger(__name__)

MANUAL_CREATION_SOURCE_ID = "prompt:manual_creation"
DEFAULT_FE_NAME = "Core_Scene"
DEFAULT_FE_DEFINITION = "该框架场景的核心参与者或状态"
MAX_INFO_CHARS = 2400
MAX_CATALOG_CHARS = 6000
FALLBACK_FRAME_NAME = "Unnamed_frame"
INVALID_NAME_CHARS = re.compile(r"[^0-9a-zA-Z_]+")
SPLIT_MERGE_GUIDE = (
    "【拆分准则】核心槽位（Core FEs）、体貌（aspect）或视角（perspective）不同的场景必须拆分为独立框架；\n"
    "【合并准则】差异仅体现为词性、语态或正反标量（如 open/close 极性）的场景必须合并为同一框架。"
)
SYSTEM_EXTRACT = "你是框架语义知识工程师，负责把原文切片提炼为 FrameNet 风格框架。"
SYSTEM_CREATE = "你是 FrameNet 框架设计专家，输出严格符合 schema 的框架定义。"


class _ElementSpec(LLMOutputSchema):
    name: str = Field(default=DEFAULT_FE_NAME)
    definition: str = Field(default=DEFAULT_FE_DEFINITION)
    is_core: bool = True


class _RelationSpec(LLMOutputSchema):
    relation_type: str = ""
    target_frame: str = ""
    note: str = ""


class _FrameSpec(LLMOutputSchema):
    frame_name: str
    definition: str
    is_lexical: bool = True
    lex_units: List[str] = Field(default_factory=list)
    frame_elements: List[_ElementSpec] = Field(default_factory=list)
    relations: List[_RelationSpec] = Field(default_factory=list)
    source_info_ids: List[str] = Field(
        default_factory=list,
        description="仅填写实际支撑本框架的输入切片 info_id 列表，严禁包含无关切片 ID",
    )
    status: Literal["draft", "verified"] = "verified"


class _ExtractionOutput(LLMOutputSchema):
    frames: List[_FrameSpec] = Field(default_factory=list)


def normalize_frame_name(raw: str) -> str:
    """把任意命名规整为标准 FrameNet 风格：^[A-Z][a-z0-9_]*$（如 Artifact_missing）"""
    parts = [p for p in INVALID_NAME_CHARS.sub("_", (raw or "").strip()).split("_") if p]
    if not parts:
        return FALLBACK_FRAME_NAME
    joined = "_".join(parts)
    name = joined[0].upper() + joined[1:].lower()
    return name if name[0].isalpha() else f"Frame_{name}"


def _resolve_relation_type(raw: str) -> Optional[FrameRelationType]:
    """把 LLM 输出的关系类型映射到原生枚举（支持英文值或中文标签）"""
    text = (raw or "").strip().casefold()
    for item in FrameRelationType:
        if text and text in (item.value.casefold(), item.category.casefold()):
            return item
    return None


def _build_elements(specs: Sequence[_ElementSpec]) -> List[FrameElement]:
    """把草案元素规整为合法 FrameElement 集合并保证至少一个 Core FE"""
    elements = [
        FrameElement(
            name=normalize_frame_name(item.name),
            definition=(item.definition or "").strip() or DEFAULT_FE_DEFINITION,
            is_core=item.is_core,
        )
        for item in specs
    ]
    if not elements:
        return [FrameElement(name=DEFAULT_FE_NAME, definition=DEFAULT_FE_DEFINITION)]
    if not any(item.is_core for item in elements):
        elements[0] = elements[0].model_copy(update={"is_core": True})
    return elements


def _build_relations(frame_name: str, specs: Sequence[_RelationSpec]) -> List[FrameOutgoingRelation]:
    """过滤非法与自环关系，生成主动正向出边集合"""
    relations: List[FrameOutgoingRelation] = []
    for item in specs:
        relation_type = _resolve_relation_type(item.relation_type)
        target = normalize_frame_name(item.target_frame) if item.target_frame else ""
        if relation_type is None or not target or target == frame_name:
            continue
        relations.append(
            FrameOutgoingRelation(
                relation_type=relation_type, target_frame=target, note=(item.note or None)
            )
        )
    return relations


def build_frame_definition(
    spec: _FrameSpec,
    source_info_ids: Sequence[str],
    default_status: Literal["draft", "verified"],
) -> FrameDefinition:
    """把 LLM 草案无损映射为 FrameDefinition（含状态位与证据指针）"""
    frame_name = normalize_frame_name(spec.frame_name)
    status = spec.status if spec.status in ("draft", "verified") else default_status
    return FrameDefinition(
        frame_name=frame_name,
        definition=(spec.definition or "").strip() or f"{frame_name} 场景的参与者与状态流转。",
        is_lexical=spec.is_lexical,
        status=status,
        frame_elements=_build_elements(spec.frame_elements),
        lex_units=list(spec.lex_units),
        relations=_build_relations(frame_name, spec.relations),
        source_info_ids=list(source_info_ids),
    )


@OrganizationPluginRegistry.register(OrgStage.EXTRACT, name="structured_llm", is_default=True)
class FrameExtractor:
    """3.2 单步框架抽取器：以目录防重对齐，输出拆分/合并裁决后的 FrameDefinition"""

    def __init__(
        self,
        llm_client: StructuredLLMProtocol,
        max_input_chars: int = MAX_INFO_CHARS,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        self._llm = llm_client
        self._max_input_chars = max(1, int(max_input_chars))
        self._timeout_seconds = timeout_seconds

    def _messages_extract(
        self, infos: Sequence[Information], catalog_summary: str
    ) -> List[Dict[str, str]]:
        """构造切片提炼提示词（携带拆分/合并准则、既有目录与精准归因约束）"""
        blocks = [
            f"### {info.info_id} (topic={info.topic or 'general'})\n"
            f"{(info.information or '')[0:self._max_input_chars]}"
            for info in infos
        ]
        user = (
            f"{SPLIT_MERGE_GUIDE}\n\n【既有框架目录（防重对齐）】\n"
            f"{(catalog_summary or '').strip()[:MAX_CATALOG_CHARS]}\n\n"
            f"【证据溯源约束】每个产出的框架必须在其 source_info_ids 中仅填写实际关联的输入切片 info_id，"
            f"严禁将无关切片的 info_id 混入。\n\n"
            f"【待提炼切片】\n" + "\n\n".join(blocks)
        )
        return [{"role": "system", "content": SYSTEM_EXTRACT}, {"role": "user", "content": user}]

    def _messages_create(
        self, instruction: str, catalog_summary: str, default_status: str
    ) -> List[Dict[str, str]]:
        """构造自然语言建框提示词（优先对齐原生 framenet_v17 命名风格）"""
        user = (
            f"{SPLIT_MERGE_GUIDE}\n\n【用户建框需求】\n{instruction}\n\n"
            f"【既有框架目录（优先复用或对齐原生命名风格）】\n"
            f"{(catalog_summary or '').strip()[:MAX_CATALOG_CHARS]}\n\n"
            f"请输出单个完整框架定义（status={default_status}），lex_units 必须含中英双语激活词元。"
        )
        return [{"role": "system", "content": SYSTEM_CREATE}, {"role": "user", "content": user}]

    async def _call(self, messages: List[Dict[str, str]], schema: Any) -> Any:
        """统一调用结构化 LLM（兼容同步实现与可配置超时）"""
        raw_call = self._llm.generate_structured(messages=messages, response_schema=schema)
        coro = raw_call if inspect.isawaitable(raw_call) else asyncio.sleep(0, result=raw_call)
        if self._timeout_seconds is not None:
            return await asyncio.wait_for(coro, timeout=self._timeout_seconds)
        return await coro

    async def extract_from_infos(
        self, infos: Sequence[Information], catalog_summary: str
    ) -> List[FrameDefinition]:
        """对比目录摘要，把切片提炼为框架集合（按白名单精确绑定切片溯源 ID）"""
        if not infos:
            return []
        output: _ExtractionOutput = await self._call(
            self._messages_extract(infos, catalog_summary), _ExtractionOutput
        )
        valid_ids = {info.info_id for info in infos}
        fallback_ids = [info.info_id for info in infos]
        frames: List[FrameDefinition] = []
        for spec in output.frames:
            matched_ids = [
                sid for sid in dict.fromkeys(spec.source_info_ids) if sid in valid_ids
            ]
            bound_ids = matched_ids if matched_ids else fallback_ids
            try:
                frames.append(build_frame_definition(spec, bound_ids, "verified"))
            except ValueError as exc:
                logger.warning("[FrameExtractor] 框架草案不合规已跳过: %s", exc)
        return frames

    async def create_from_prompt(
        self,
        instruction: str,
        catalog_summary: str,
        default_status: Literal["draft", "verified"] = "verified",
    ) -> FrameDefinition:
        """响应自然语言建框需求，生成完整 FrameDefinition（证据指针为手动创建标记）"""
        output: _FrameSpec = await self._call(
            self._messages_create(instruction, catalog_summary, default_status), _FrameSpec
        )
        return build_frame_definition(output, [MANUAL_CREATION_SOURCE_ID], default_status)
