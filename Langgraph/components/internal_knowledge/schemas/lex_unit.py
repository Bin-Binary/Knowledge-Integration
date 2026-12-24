# /components/internal_knowledge/schemas/lex_unit.py
"""链接层数据契约：lex_units/<lu>.json 词元路由 + 配价特征 + 模板化代表样本。

链接层是**派生投影**（`derived_from="instances"`），`count` / `total_annotated` 落盘值仅为缓存，
重建时必须由实例层全量覆盖；`annotations[]` 只保留代表样本（I3）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import Field, field_validator, model_validator

from components.internal_knowledge.schemas.frame import FRAME_NAME_PATTERN
from schemas.base import ImmutableSchema

LU_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_'\-.]*\.(?:v|n|a|r|s|adv)$"
MAX_ANNOTATIONS_PER_LU = 20
DERIVED_FROM_INSTANCES = "instances"


class BoundFrame(ImmutableSchema):
    """框架路由条目：`frame_name` 外键 + `allowed_fes` 合法槽位白名单（Schema Guardrail）"""

    frame_name: str = Field(..., pattern=FRAME_NAME_PATTERN, description="目标框架外键")
    allowed_fes: List[str] = Field(..., description="合法槽位白名单，非空；越界即判幻觉拦截")

    @field_validator("allowed_fes")
    @classmethod
    def _validate_allowed_fes(cls, fes: List[str]) -> List[str]:
        unique = list(dict.fromkeys(fe.strip() for fe in fes if fe and fe.strip()))
        if not unique:
            raise ValueError("allowed_fes 至少需要 1 个合法槽位")
        return unique


class FeRealization(ImmutableSchema):
    """单个 FE 的可执行提取规则（命名捕获组正则 + 句法线索 + 命中频次 + 证据指针）"""

    pattern: str = Field(..., min_length=1, description="带 (?P<FE>...) 命名捕获组的正则")
    syntax_type: str = Field(..., min_length=1, description="句法结构分类标签（如 PP[from] / NP_Obj）")
    count: int = Field(default=0, ge=0, description="规则命中频次（派生缓存，调度权重）")
    anno_ids: List[str] = Field(default_factory=list, description="触发该规则的代表样本指针")

    @field_validator("anno_ids")
    @classmethod
    def _dedupe_anno_ids(cls, ids: List[str]) -> List[str]:
        return list(dict.fromkeys(anno_id for anno_id in ids if anno_id))


class Valence(ImmutableSchema):
    """按框架分组的配价统计：先验概率分母 + 按槽位聚合的倒排特征字典"""

    frame_name: str = Field(..., pattern=FRAME_NAME_PATTERN, description="配价所属框架命名空间")
    total_annotated: int = Field(default=0, ge=0, description="该框架下历史总命中数（派生缓存）")
    fe_realizations: Dict[str, List[FeRealization]] = Field(
        default_factory=dict, description="FE 名 ➔ 提取规则列表"
    )

    @model_validator(mode="after")
    def _validate_realization_keys(self) -> "Valence":
        for fe_name, realizations in self.fe_realizations.items():
            if not fe_name or not fe_name.strip():
                raise ValueError(f"框架 '{self.frame_name}' 的 fe_realizations 存在空槽位名")
            if any(not realization.pattern for realization in realizations):
                raise ValueError(f"框架 '{self.frame_name}' 的 '{fe_name}' 存在空正则")
        return self


class LexLabel(ImmutableSchema):
    """链接层标签：触发词锚点（`target`+`lu`）或 FE 槽位（`frame`+`fe`+`span`），二者互斥"""

    target: Optional[str] = Field(default=None, description="句中实际出现的触发词词形")
    lu: Optional[str] = Field(default=None, description="归一化词元主键（target 形态必备）")
    frame: Optional[str] = Field(default=None, description="槽位所属框架（FE 形态必备）")
    fe: Optional[str] = Field(default=None, description="框架元素名（FE 形态必备）")
    span: Optional[str] = Field(default=None, description="槽位取值（允许占位符，仅链接层）")

    @model_validator(mode="after")
    def _validate_label_shape(self) -> "LexLabel":
        target_shape = self.target is not None and self.lu is not None
        fe_shape = self.frame is not None and self.fe is not None and self.span is not None
        if target_shape == fe_shape:
            raise ValueError("LexLabel 必须且仅能是 target+lu 或 frame+fe+span 两种形态之一")
        if target_shape and any(v is not None for v in (self.frame, self.fe, self.span)):
            raise ValueError("LexLabel 的触发词形态不得混入 frame / fe / span 字段")
        if fe_shape and self.target is not None:
            raise ValueError("LexLabel 的 FE 形态不得混入 target 字段")
        return self


class LexAnnotation(ImmutableSchema):
    """模板化代表样本（文本形态为 `Downloading from <URL>`，与实例层逐字原文互为双投影）"""

    anno_id: str = Field(..., min_length=1, description="与实例层 anno_id 同值的全局 join key")
    source_info_id: str = Field(..., min_length=1, description="实例层文件外键（= 实例层文件名）")
    frame_name: str = Field(..., pattern=FRAME_NAME_PATTERN, description="该句实际激活的事件框架")
    text: str = Field(..., min_length=1, description="模板化文本（保留 <URL> / <NUM> 占位符）")
    labels: List[LexLabel] = Field(default_factory=list, description="结构化语义角色序列")


class LexUnitDefinition(ImmutableSchema):
    """词元定义（`lex_units/<lu>.json`，文件名与 `name` 严格一致）：路由表 + 配价 + 代表样本"""

    name: str = Field(..., pattern=LU_NAME_PATTERN, description="词元主键（含词性后缀），= 文件名")
    pos: str = Field(..., min_length=1, description="词性消歧约束（V / N / A ...）")
    definition: str = Field(..., min_length=1, description="语义边界说明书（注入 LLM 判定）")
    bound_frames: List[BoundFrame] = Field(..., description="多框架分发路由表，非空")
    valences: List[Valence] = Field(default_factory=list, description="按框架分组的配价统计")
    annotations: List[LexAnnotation] = Field(
        default_factory=list, description="模板化代表样本（每 (lu, frame) 上限 20）"
    )
    derived_from: Literal["instances"] = Field(
        default=DERIVED_FROM_INSTANCES, description="投影来源声明：重建入口据此全量重算"
    )

    @field_validator("bound_frames")
    @classmethod
    def _validate_bound_frames(cls, frames: List[BoundFrame]) -> List[BoundFrame]:
        if not frames:
            raise ValueError("bound_frames 至少需要绑定 1 个框架")
        names = [bound.frame_name for bound in frames]
        if len(set(names)) != len(names):
            raise ValueError("bound_frames 的 frame_name 不可重复")
        return frames

    @model_validator(mode="after")
    def _validate_cross_layer(self) -> "LexUnitDefinition":
        bound_names = self.bound_frame_names
        for valence in self.valences:
            if valence.frame_name not in bound_names:
                raise ValueError(
                    f"价模式框架 '{valence.frame_name}' 未绑定到词元 '{self.name}'（违反 C2）"
                )
            allowed = set(self.allowed_fes(valence.frame_name))
            stray = [fe for fe in valence.fe_realizations if fe not in allowed]
            if stray:
                raise ValueError(
                    f"价模式槽位 {stray} 越界，不在 '{valence.frame_name}' 的 allowed_fes 白名单内"
                )
        seen: Dict[str, str] = {}
        per_frame: Dict[str, int] = {}
        for annotation in self.annotations:
            if annotation.anno_id in seen:
                raise ValueError(f"annotations 中 anno_id '{annotation.anno_id}' 重复")
            seen[annotation.anno_id] = annotation.frame_name
            if annotation.frame_name not in bound_names:
                raise ValueError(
                    f"标注 '{annotation.anno_id}' 挂到未绑定框架 '{annotation.frame_name}'（违反 C2）"
                )
            per_frame[annotation.frame_name] = per_frame.get(annotation.frame_name, 0) + 1
        for frame_name, count in per_frame.items():
            if count > MAX_ANNOTATIONS_PER_LU:
                raise ValueError(
                    f"词元 '{self.name}' 在框架 '{frame_name}' 的代表样本 {count} 条，"
                    f"超过上限 {MAX_ANNOTATIONS_PER_LU}（违反 I3）"
                )
        return self

    @property
    def bound_frame_names(self) -> Tuple[str, ...]:
        """已绑定的框架名集合（激活期候选路由白名单）"""
        return tuple(bound.frame_name for bound in self.bound_frames)

    def allowed_fes(self, frame_name: str) -> Tuple[str, ...]:
        """指定框架下的合法槽位白名单（越界即判幻觉）"""
        for bound in self.bound_frames:
            if bound.frame_name == frame_name:
                return tuple(bound.allowed_fes)
        return ()

    def annotation_ids(self) -> Tuple[str, ...]:
        """本文件全部代表样本的 anno_id（C1 校验的取值域）"""
        return tuple(annotation.anno_id for annotation in self.annotations)


def parse_lex_unit(payload: Any) -> LexUnitDefinition:
    """原始 JSON 负载 ➔ LexUnitDefinition（Schema 门禁统一入口）"""
    return LexUnitDefinition.model_validate(payload)