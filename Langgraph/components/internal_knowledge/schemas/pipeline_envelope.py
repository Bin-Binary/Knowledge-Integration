# /components/internal_knowledge/schemas/pipeline_envelope.py
"""全链路统一传输载体（采集 -> 抽取 -> 存储），仅承载新建阶段（Creation Phase）所需字段。"""
from typing import Any, List, Optional

from pydantic import Field, field_validator

from schemas.base import ImmutableSchema
from components.internal_knowledge.schemas.frame import FrameDefinition
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceURI

_LIST_FIELDS = ("source_locators", "raw_infos", "extracted_frames", "storage_receipts")


class StorageReceipt(ImmutableSchema):
    """存储后端落盘回执（内聚辅助结构，支持多异构存储同时写入的状态追踪）"""

    backend_type: str = Field(..., description="存储后端标识（如 frame_vault, milvus, neo4j）")
    saved_locations: List[str] = Field(default_factory=list, description="落盘物理路径或记录 ID")
    success: bool = Field(default=True, description="是否写入成功")


class PipelineEnvelope(ImmutableSchema):
    """全链路统一传输载体（贯穿 采集 -> 抽取 -> 存储 三个阶段）"""

    trace_id: str = Field(..., min_length=1, description="全链路闭环追踪 ID")
    source_locators: List[SourceURI] = Field(
        default_factory=list, description="待采集的强类型数据源定位符列表"
    )
    raw_infos: List[Information] = Field(
        default_factory=list, description="采集产出的原子信息片段集合"
    )
    extracted_frames: List[FrameDefinition] = Field(
        default_factory=list, description="抽取产出的语义框架集合（待归档新建）"
    )
    storage_receipts: List[StorageReceipt] = Field(
        default_factory=list, description="各存储后端的落盘回执列表（跨轮次累加保留）"
    )

    @field_validator(*_LIST_FIELDS, mode="before")
    @classmethod
    def coerce_none_lists(cls, value: Optional[List[Any]]) -> List[Any]:
        """容错：防止外部显式传入 null 导致类型校验失败"""
        return value if value is not None else []