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
    "【拆分红线（Split Boundaries）】核心槽位（Core FEs）、使动/始动体貌（Causative/Inchoative Aspect）、"
    "参与者视角（Perspective）或背景前置预设（Presupposition）不同的场景必须拆分为独立 Frame；\n"
    "【合并铁线（Merge Invariants）】差异仅体现为词性/语态变体（POS/Voice）、正反标量两极（Scalar Polarity）"
    "或同义缩写（Alias/Register）的场景必须合并为同一 Frame。"
)
SYSTEM_EXTRACT = "你是 FrameNet 框架语义知识工程师，负责将异构文本切片提炼为正交、无冗余的领域语义框架。"
SYSTEM_CREATE = "你是 FrameNet 框架架构专家，负责输出严格符合 Schema 契约的原子框架定义。"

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
    """把 LLM 草案无损映射为 FrameDefinition（严守 FrameNet 词汇/非词汇语义边界与 Pydantic 契约）
    Frame 词汇属性与词元 (lex_units) 归一化状态机：
    | 输入场景 | 处理动作 | 输出状态 | 工程意图 / 约束评估 |
    | :--- | :--- | :--- | :--- |
    | is_lexical=True, 2+ 词元 | 保序去重，原样保留 | is_lexical=True, len >= 2 | 正常直通落盘 (Pass-through) |
    | is_lexical=True, 1 词元 | 自动补齐短语变体 (如 "a b" -> "a_b") | is_lexical=True, len == 2 | 满足最小基数约束，防止高价值框架被误丢弃 |
    | is_lexical=True, 0 词元 | 判定为模型误标，降级为非词汇框架 | is_lexical=False, len == 0 | 类型纠偏 (Type Coercion)，避免硬凑噪声词元 |
    | is_lexical=False, 任意词元 | 强制清空 lex_units | is_lexical=False, len == 0 | 强制维持非词汇拓扑枢纽不变量 (Zero-LU Invariant) |
    """
    frame_name = normalize_frame_name(spec.frame_name)
    status = spec.status if spec.status in ("draft", "verified") else default_status
    definition = (spec.definition or "").strip() or f"{frame_name} 场景的参与者与状态流转。"

    # 1. 词元规范化与大小写无关去重（保留原始大小写形态）
    cleaned_lex_units: List[str] = []
    seen_lower: set[str] = set()
    for raw_lu in spec.lex_units:
        lu = (raw_lu or "").strip()
        if lu and lu.casefold() not in seen_lower:
            seen_lower.add(lu.casefold())
            cleaned_lex_units.append(lu)

    effective_is_lexical = bool(spec.is_lexical)

    if effective_is_lexical:
        # 2. 词汇框架补全策略（Strict Bilingual/Canonical Fallback）：
        #    - 若仅有 1 个词元：用规范化框架短语补足第 2 个激活词，保住框架不因数量校验被丢弃
        #    - 若为 0 个词元：说明模型误标了 is_lexical=True（实为抽象概念），自动降级为非词汇框架
        if len(cleaned_lex_units) == 1:
            fallback_lu = frame_name.lower().replace("_", " ")
            if fallback_lu.casefold() not in seen_lower:
                cleaned_lex_units.append(fallback_lu)
            else:
                # 极端情况：唯一词元恰好等于框架短语本身，追加带词性后缀的规范化变体满足 >=2 契约
                cleaned_lex_units.append(f"{fallback_lu}.n")
        elif len(cleaned_lex_units) == 0:
            effective_is_lexical = False
    else:
        # 3. 非词汇框架（Topological Hub / Scenario）严格清空激活词，保持纯概念连接属性
        cleaned_lex_units = []

    return FrameDefinition(
        frame_name=frame_name,
        definition=definition,
        is_lexical=effective_is_lexical,
        status=status,
        frame_elements=_build_elements(spec.frame_elements),
        lex_units=cleaned_lex_units,
        relations=_build_relations(frame_name, spec.relations),
        source_info_ids=list(dict.fromkeys(source_info_ids)),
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
        """构造切片提炼提示词（携带拆分/合并准则、既有目录、词元提取与精准归因约束）"""
        blocks = [
            f"### {info.info_id} (topic={info.topic or 'general'})\n"
            f"{(info.information or '')[0:self._max_input_chars]}"
            for info in infos
        ]
        user = (
            f"{SPLIT_MERGE_GUIDE}\n\n"
            f"【既有框架目录（Catalog Deduplication Alignment）】\n"
            f"{(catalog_summary or '').strip()[:MAX_CATALOG_CHARS]}\n\n"
            f"【抽取契约与结构化约束（Extraction & Grounding Contracts）】\n"
            f"1. **最小证据闭环（Minimal Evidence Grounding）**：`source_info_ids` 仅允许填入**直接支撑该 Frame 的输入切片 ID 子集**，严禁批次广播污染（Batch Broadcast Pollution）。\n"
            f"2. **词汇唤起绑定（Lexical Evocation Binding）**：除纯粹的抽象背景枢纽（Abstract Background Scenario）外，凡包含**显式触发词元、领域专有签名或固定模式串（Explicit Lexical Triggers / Domain Signatures）**的场景，强制置 `is_lexical=True`，并将高区分度触发词抽取至 `lex_units`。\n"
            f"3. **标准命名范式（Canonical FrameNet Casing）**：`frame_name` 严格遵循 `^[A-Z][a-z0-9_]*$`（仅首字母大写、其余小写下划线分词）。\n\n"
            f"【待提炼切片（Target Slices）】\n" + "\n\n".join(blocks)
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
        self,
        infos: Sequence[Information],
        catalog_summary: str,
        batch_size: int = 5,
        max_concurrency: int = 3,
    ) -> List[FrameDefinition]:
        """对比目录摘要，分批并发把切片提炼为框架集合（防止单次批次过大引发推理超时或输出截断）"""
        if not infos:
            return []

        step = max(1, int(batch_size))
        chunks = [infos[i : i + step] for i in range(0, len(infos), step)]
        semaphore = asyncio.Semaphore(max(1, int(max_concurrency)))

        async def _extract_batch(batch: Sequence[Information]) -> List[FrameDefinition]:
            async with semaphore:
                output: _ExtractionOutput = await self._call(
                    self._messages_extract(batch, catalog_summary), _ExtractionOutput
                )
            valid_ids = {info.info_id for info in batch}
            fallback_ids = [info.info_id for info in batch]
            batch_frames: List[FrameDefinition] = []
            for spec in output.frames:
                matched_ids = [
                    sid for sid in dict.fromkeys(spec.source_info_ids) if sid in valid_ids
                ]
                bound_ids = matched_ids if matched_ids else fallback_ids
                try:
                    batch_frames.append(build_frame_definition(spec, bound_ids, "verified"))
                except ValueError as exc:
                    logger.warning("[FrameExtractor] 框架草案不合规已跳过: %s", exc)
            return batch_frames

        results = await asyncio.gather(*(_extract_batch(chunk) for chunk in chunks))
        merged: List[FrameDefinition] = []
        for group in results:
            merged.extend(group)
        return merged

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
