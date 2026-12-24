# /components/internal_knowledge/schemas/frame.py
"""框架语义层数据契约（FrameNet v17 原生结构 + 领域增量同构扩展）。

单一事实源（SSOT）：`<vault_root>/frames/<FrameName>.json`，文件名与 `frame_name` 严格同名绑定。
关系仅存储主动正向出边（反向镜像关系由存储层加载时在内存推导，不落盘）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import Field, field_validator, model_validator

from schemas.base import DocumentedEnum, ImmutableSchema

FRAME_NAME_PATTERN = r"^[A-Z][a-zA-Z0-9_]*$"
MIN_LEX_UNITS_FOR_LEXICAL = 2
SEED_SOURCE_ID = "seed:framenet_v17"


class FrameRelationType(DocumentedEnum):
    """8 种原生主动正向框架关系（反向镜像不存盘；See also 严禁参与自动扩散）"""

    INHERITANCE = (
        "Inherits from",
        "继承",
        "子框架是父框架的精确特化（Is-A），继承父框架所有核心槽位约束",
    )
    USING = ("Uses", "使用", "当前框架在语义或执行上预设、依赖目标背景框架")
    SUBFRAME = ("Subframe of", "子事件", "当前框架是复杂宏观事件流中的一个子阶段")
    PRECEDES = ("Precedes", "时序前置", "在同一宏观流程下，源框架在时间或逻辑上先于目标框架发生")
    PERSPECTIVE_ON = ("Perspective on", "视角", "源框架是从特定参与者视角对中性背景框架的刻画")
    CAUSATIVE_OF = ("Is Causative of", "致使", "源框架动作直接导致目标状态或事件框架的发生")
    INCHOATIVE_OF = ("Is Inchoative of", "起始", "源框架描述进入目标稳定状态框架的起始变化过程")
    SEE_ALSO = ("See also", "参见", "两个框架因激活词重叠易混淆，仅作边界对比，不参与自动扩散")


class FrameElement(ImmutableSchema):
    """框架元素（FE）：Core FE 定义场景唯一性，Peripheral FE 按需补充"""

    name: str = Field(..., pattern=FRAME_NAME_PATTERN, description="FE 名称（首字母大写蛇形）")
    definition: str = Field(..., min_length=1, description="FE 的语义定义")
    is_core: bool = Field(default=True, description="是否为核心元素（Core FE）")


class FrameOutgoingRelation(ImmutableSchema):
    """框架主动正向出边（内聚于起点框架 JSON，禁止自环）"""

    relation_type: FrameRelationType = Field(..., description="主动正向框架关系类型")
    target_frame: str = Field(..., pattern=FRAME_NAME_PATTERN, description="目标框架名")
    note: Optional[str] = Field(default=None, description="关系备注（可缺省）")


class FrameDefinition(ImmutableSchema):
    """框架定义（唯一事实源）：Definition + FE + LU + Outgoing Relations + 证据指针"""

    frame_name: str = Field(
        ..., pattern=FRAME_NAME_PATTERN, description="框架名，严格绑定文件名 <FrameName>.json"
    )
    definition: str = Field(..., min_length=1, description="场景参与者与状态流转的语义定义")
    is_lexical: bool = Field(default=True, description="是否可被激活词唤醒（*_scenario 枢纽为 False）")
    status: Literal["draft", "verified"] = Field(default="verified", description="准入状态位")
    frame_elements: List[FrameElement] = Field(..., description="框架元素集合（至少 1 个 Core FE）")
    lex_units: List[str] = Field(default_factory=list, description="激活词元（LU）集合")
    relations: List[FrameOutgoingRelation] = Field(
        default_factory=list, description="主动正向出边集合（禁止自环）"
    )
    source_info_ids: List[str] = Field(
        default_factory=list,
        json_schema_extra={"derived": True},
        description=(
            "派生只读缓存：唯一逐字事实源是 instances/<info_id>.jsonl，由实例层聚合、启动期重建；"
            "写入侧禁止直接修改，缓存漂移由 verify_integrity() 兜底校正"
        ),
    )
    is_seed: bool = Field(
        default=False,
        description=(
            "原生 framenet_v17 种子标记（独立持久化布尔，禁止由 source_info_ids 派生）；"
            "实例层落地后种子指针为空，派生判定会恒为 False，将击穿 D4 保护与 GC_ROOT"
        ),
    )

    @field_validator("frame_elements")
    @classmethod
    def _validate_frame_elements(cls, elements: List[FrameElement]) -> List[FrameElement]:
        if not elements:
            raise ValueError("frame_elements 至少需要 1 个元素")
        names = [element.name for element in elements]
        if len(set(names)) != len(names):
            raise ValueError("frame_elements 的 name 不可重复")
        if not any(element.is_core for element in elements):
            raise ValueError("frame_elements 至少需要 1 个 is_core=True 的核心元素")
        return elements

    @field_validator("lex_units")
    @classmethod
    def _normalize_lex_units(cls, units: List[str]) -> List[str]:
        return list(dict.fromkeys(unit.strip() for unit in units if unit and unit.strip()))

    @field_validator("relations")
    @classmethod
    def _dedupe_relations(
        cls, relations: List[FrameOutgoingRelation]
    ) -> List[FrameOutgoingRelation]:
        unique: Dict[Tuple[str, str], FrameOutgoingRelation] = {}
        for relation in relations:
            unique.setdefault((relation.relation_type.value, relation.target_frame), relation)
        return list(unique.values())

    @field_validator("source_info_ids")
    @classmethod
    def _dedupe_source_ids(cls, ids: List[str]) -> List[str]:
        return list(dict.fromkeys(info_id.strip() for info_id in ids if info_id and info_id.strip()))

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_seed_marker(cls, data: Any) -> Any:
        """v1 迁移：旧盘文件用 source_info_ids 内的 'seed:framenet_v17' 标记种子，落盘即归一为 is_seed"""
        if isinstance(data, dict) and "is_seed" not in data:
            ids = data.get("source_info_ids") or []
            if SEED_SOURCE_ID in ids:
                return {
                    **data,
                    "is_seed": True,
                    "source_info_ids": [i for i in ids if i != SEED_SOURCE_ID],
                }
        return data

    @model_validator(mode="after")
    def _validate_invariants(self) -> "FrameDefinition":
        if self.is_lexical and len(self.lex_units) < MIN_LEX_UNITS_FOR_LEXICAL:
            raise ValueError(
                f"is_lexical=True 时 lex_units 去重后至少需要 {MIN_LEX_UNITS_FOR_LEXICAL} 个有效词元"
            )
        if not self.source_info_ids and not self.is_seed:
            raise ValueError("非种子框架的 source_info_ids 新建时必须非空（证据不可压缩，只压缩索引）")
        if SEED_SOURCE_ID in self.source_info_ids:
            raise ValueError(
                f"source_info_ids 是派生只读缓存，不得混入种子标记 '{SEED_SOURCE_ID}'，请改用 is_seed=True"
            )
        if any(relation.target_frame == self.frame_name for relation in self.relations):
            raise ValueError(f"框架 '{self.frame_name}' 的关系禁止自环")
        return self

    @property
    def core_elements(self) -> List[FrameElement]:
        """核心框架元素（定义场景唯一性的必填槽位）"""
        return [element for element in self.frame_elements if element.is_core]

    @property
    def peripheral_elements(self) -> List[FrameElement]:
        """外围框架元素（时间/手段等按需补充槽位）"""
        return [element for element in self.frame_elements if not element.is_core]


class DeletePolicy(DocumentedEnum):
    """删除阶段策略：默认阻断，显式声明才允许破坏性重写上游拓扑"""

    RESTRICT = ("restrict", "阻断", "存在下游入边时阻断删除并抛出 FrameInUseError")
    REPARENT = (
        "reparent",
        "继承重挂载",
        "若被删节点 B 继承自 A，把所有 C --[Inherits from]--> B 重写为 C --[Inherits from]--> A",
    )
    PRUNE_EDGES = ("prune_edges", "强制剥离", "删除前从所有上游框架 JSON 中移除指向被删框架的关系边")


class FrameInUseError(RuntimeError):
    """DeletePolicy.RESTRICT 阻断删除时携带的完整依赖清单"""

    def __init__(self, target_frame: str, referencing_frames: List[str]) -> None:
        self.target_frame = target_frame
        self.referencing_frames = list(referencing_frames)
        super().__init__(
            f"框架 '{target_frame}' 仍被 {len(self.referencing_frames)} 个上游框架引用，"
            f"禁止删除：{', '.join(self.referencing_frames)}"
        )


class HealthReport(ImmutableSchema):
    """自愈健康检查报告：verify_integrity 的唯一返回值"""

    is_healthy: bool = Field(default=True, description="是否不存在无法自愈的断链与缺失引用")
    total_frames: int = Field(default=0, ge=0, description="框架总数（含自愈补全的原生框架）")
    total_informations: int = Field(default=0, ge=0, description="原文切片文件总数")
    healed_seeds: List[str] = Field(
        default_factory=list, description="自愈补全的原生 framenet_v17 框架名"
    )
    dangling_relations: List[str] = Field(
        default_factory=list, description="无法自愈的断链描述，如 'Code_refactoring -> Unknown_frame'"
    )
    missing_info_refs: List[str] = Field(
        default_factory=list, description="框架引用的缺失切片 ID"
    )
    index_rebuilt: bool = Field(default=False, description="是否触发 frame_index.json 自愈重建")
    layer_violations: List[str] = Field(
        default_factory=list,
        description="跨层完整性校验 C1–C5 失败明细（链接层 / 实例层 / 反向索引）",
    )
    derived_cache_fixed: List[str] = Field(
        default_factory=list,
        description="由实例层重建并覆盖 source_info_ids 派生缓存的框架名",
    )
    anno_index_rebuilt: bool = Field(
        default=False, description="是否触发 publish/anno_index.json 反向索引重建"
    )