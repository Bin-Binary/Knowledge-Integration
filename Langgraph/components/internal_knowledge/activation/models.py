# /components/internal_knowledge/activation/models.py
"""激活流水线中间不可变载体：归一化查询、计分候选与最终激活结果。"""
from __future__ import annotations

from typing import List, Set

from pydantic import Field

from schemas.base import ImmutableSchema

TRACK_EN = "en"
TRACK_ZH = "zh"
TRACK_VECTOR = "vector"


class NormalizedQuery(ImmutableSchema):
    """归一化查询：原文 + 英文还原词元 + 中文连续片段 + 中文双字滑窗"""

    raw_query: str = Field(..., min_length=1, description="用户原始查询")
    en_tokens: List[str] = Field(default_factory=list, description="英文归一化词元")
    zh_segments: List[str] = Field(default_factory=list, description="中文连续片段")
    zh_bigrams: Set[str] = Field(default_factory=set, description="中文双字滑窗集合")


class ScoredFrameEntry(ImmutableSchema):
    """计分后的入口框架候选"""

    frame_name: str = Field(..., min_length=1, description="框架名")
    score: float = Field(default=0.0, description="双轨合成得分")
    matched_tracks: List[str] = Field(
        default_factory=list, description="命中轨道（en / zh / vector）"
    )


class ActivationResult(ImmutableSchema):
    """激活结果：入口框架 + 扩散背景 + 证据句柄 + 静态认知前缀"""

    is_activated: bool = Field(default=False, description="是否成功激活")
    entry_frames: List[ScoredFrameEntry] = Field(
        default_factory=list, description="收敛后的入口框架"
    )
    diffused_frames: List[str] = Field(default_factory=list, description="正向出边扩散背景框架")
    source_info_ids: List[str] = Field(
        default_factory=list, description="聚合去重后的原文切片句柄"
    )
    rendered_prefix: str = Field(default="", description="静态认知前缀（未激活时为空串）")