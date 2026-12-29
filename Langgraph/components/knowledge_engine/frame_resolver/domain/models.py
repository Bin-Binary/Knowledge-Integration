from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


# ==================== 1. 状态与关系枚举 ====================

class FrameStatus(str, Enum):
    AUTO_LEARNED = "auto_learned"  # 分支 B/C 自动建帧，处于观察期
    VERIFIED = "verified"          # 人工审核或命中达标转正，正式生效
    DEPRECATED = "deprecated"      # 僵尸清理或合并后淘汰


class TaskBindStatus(str, Enum):
    CREATED = "Created"            # 一阶段半实例化完成，Frame 游离
    FRAME_LOCKED = "Frame_Locked"  # 阶段 2 消歧/建帧锁定唯一 Frame
    COMMITTED = "Committed"        # 阶段 3 角色抽取完成并落盘
    DROPPED = "Dropped"            # 触发噪音熔断，优雅丢弃

# ==================== 2. 独立基础值对象 ====================

class TextSpan(BaseModel):
    """本模块独立的精确字符跨度定义，支持连续词及非连续 MWE"""
    span_text: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_bounds(self) -> "TextSpan":
        if not (self.end > self.start):
            raise ValueError(f"Invalid span bounds: start={self.start}, end={self.end}")
        if (self.end - self.start) != len(self.span_text):
            raise ValueError(
                f"Span length mismatch: '{self.span_text}' (len={len(self.span_text)}) "
                f"vs [{self.start}, {self.end})"
            )
        return self


class FrameElementDef(BaseModel):
    """场景层语义槽位定义"""
    name: str
    definition: str
    is_core: bool = True


class FrameRelation(BaseModel):
    """框架间拓扑关系边"""
    relation_type: FrameRelationType
    target_frame: str


class RoleExtraction(BaseModel):
    """二阶段槽位抽取与共指消解结果"""
    text: Optional[str] = None          # 原文显性文本片段；表层省略时为 None
    resolved_entity: str                # 结合前文滑窗还原后的标准实体名（供图谱建边）


# ==================== 3. 持久化实体模型 ====================

class FrameObj(BaseModel):
    """[持久化 1] 场景本体层 (frames/{frame_name}.json) & 内存主索引"""
    frame_name: str
    definition: str
    status: FrameStatus = FrameStatus.AUTO_LEARNED
    hit_count: int = Field(default=1, ge=0)
    last_seen_at: float = Field(default_factory=time.time)
    lex_units: List[str] = Field(default_factory=list)
    frame_elements: List[FrameElementDef] = Field(default_factory=list)
    relations: List[FrameRelation] = Field(default_factory=list)

    @property
    def core_fe_names(self) -> List[str]:
        return [fe.name for fe in self.frame_elements if fe.is_core]


class InstanceRecord(BaseModel):
    """[持久化 2] 实例图谱层 (instances/{frame_name}.jsonl) Append-Only 记录"""
    anno_id: str = Field(default_factory=lambda: f"anno_{uuid.uuid4().hex[:12]}")
    frame_name: str
    lu: str
    text_raw: str
    target_spans: List[TextSpan]
    roles: Dict[str, RoleExtraction] = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)

    @model_validator(mode="after")
    def validate_target_spans(self) -> "InstanceRecord":
        for sp in self.target_spans:
            actual = self.text_raw[sp.start:sp.end]
            if actual != sp.span_text:
                raise ValueError(
                    f"Target span mismatch in text_raw: expected '{sp.span_text}', "
                    f"got '{actual}' at [{sp.start}, {sp.end})"
                )
        return self


# ==================== 4. 运行态半实例化骨架 ====================

class TaskSkeleton(BaseModel):
    """[内存态] 纯粹的内部任务骨架，不感知任何外部上游模块的模型结构"""
    task_id: str = Field(default_factory=lambda: f"task_{uuid.uuid4().hex[:10]}")
    prev_sentences: List[str] = Field(default_factory=list)
    text_raw: str
    candidate_lu: str
    target_spans: List[TextSpan]
    candidate_frames: List[str] = Field(default_factory=list)
    locked_frame_name: Optional[str] = None
    bind_status: TaskBindStatus = TaskBindStatus.CREATED

    def lock_frame(self, frame_name: str) -> None:
        self.locked_frame_name = frame_name
        self.bind_status = TaskBindStatus.FRAME_LOCKED

    def to_instance_record(self, roles: Dict[str, RoleExtraction]) -> InstanceRecord:
        if not self.locked_frame_name:
            raise RuntimeError("TaskSkeleton must lock a frame before committing.")
        self.bind_status = TaskBindStatus.COMMITTED
        return InstanceRecord(
            frame_name=self.locked_frame_name,
            lu=self.candidate_lu,
            text_raw=self.text_raw,
            target_spans=self.target_spans,
            roles=roles,
        )


class FrameRelationType(str, Enum):
    INHERITS_FROM = "Inherits from"
    USES = "Uses"
    SUBFRAME_OF = "Subframe of"
    PRECEDES = "Precedes"
    PERSPECTIVE_ON = "Perspective on"
    IS_CAUSATIVE_OF = "Is Causative of"
    IS_INCHOATIVE_OF = "Is Inchoative of"
    SEE_ALSO = "See also"

# 内存反向镜像标签映射（仅内存推导展示，绝不入库存储）
REVERSE_RELATION_LABELS: Dict[FrameRelationType, Optional[str]] = {
    FrameRelationType.INHERITS_FROM: "Is Inherited by",
    FrameRelationType.USES: "Is Used by",
    FrameRelationType.SUBFRAME_OF: "Has Subframe(s)",
    FrameRelationType.PRECEDES: "Is Preceded by",
    FrameRelationType.PERSPECTIVE_ON: "Is Perspectivized in",
    FrameRelationType.IS_CAUSATIVE_OF: None,
    FrameRelationType.IS_INCHOATIVE_OF: None,
    FrameRelationType.SEE_ALSO: "See also",
}

class IncomingFrameRelation(BaseModel):
    """内存推导的反向镜像关系边（仅供查询层返回，绝不写入 frames/*.json）"""
    relation_type: str   # 如 "Is Inherited by", "Has Subframe(s)", "Is Preceded by"
    source_frame: str    # 指向当前框架的起点框架名称

class FrameTopologyView(BaseModel):
    """单个框架的完整双向图谱视图（供规划与场景代理全貌探索）"""
    frame: FrameObj
    outgoing_relations: List[FrameRelation] = Field(default_factory=list)
    incoming_relations: List[IncomingFrameRelation] = Field(default_factory=list)

class DiffusedFrameContext(BaseModel):
    """
    运行期前缀扩散结果（专为降低上层 Agent 上下文消耗设计）：
    - 严格按扩散策略合并 Inherited / Uses / Perspective on 的 Core FEs
    - 提取 Precedes / Is Causative of 作为下一步规划指引
    - 严格隔离 See also，绝不混入上下文
    """
    anchor_frame_name: str
    anchor_definition: str
    merged_core_elements: List[FrameElementDef] = Field(default_factory=list)
    peripheral_elements: List[FrameElementDef] = Field(default_factory=list)
    inherited_backgrounds: List[str] = Field(default_factory=list)  # 强扩散带出的上位/依赖定义摘要
    macro_workflows: List[str] = Field(default_factory=list)        # 中扩散(Subframe of)带出的宏观流程
    next_step_hints: List[str] = Field(default_factory=list)        # 时序/因果扩散(Precedes / Causative)提示下一步
    prev_step_hints: List[str] = Field(default_factory=list)        # 反向入边(Is Preceded by)提示前置依赖
