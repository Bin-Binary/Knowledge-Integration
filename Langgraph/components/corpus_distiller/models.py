"""语料蒸馏层核心数据模型：屏蔽日志、文档、代码、配置四类异构源的形态差异。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Literal

SourceKind = Literal["log", "doc", "code", "config"]


@dataclass(frozen=True)
class DistilledUnit:
    """跨源统一蒸馏单元（Stage 1 标准化输出 -> 映射为 Information）"""

    text: str             # 清洗并变量泛化后的高纯度单句/事件模板
    weight: int           # 统一语义权重（日志为频次 freq，文档/代码/配置为位置或级别权重）
    source_kind: SourceKind  # 来源类别标识（log / doc / code / config）
    anchor: str           # 原始位置锚点（如 rank=1, sec=arch_mismatch, line=42）


@dataclass(frozen=True)
class CandidateLU:
    """候选词元种子对象（Stage 2 标准化输出 -> 供 Stage 3 AI 聚类生成 Frame & LexUnit）"""

    lu: str               # 归一化词元名（如 download.v, arch_mismatch.n, 架构错配.n）
    category: str         # 句法/语义类别（Core_Verb, Event_Noun, State_Adj, MWE_*, CJK_Term）
    weighted_freq: int    # 跨源累计加权总分
    sources: List[str] = field(default_factory=list)   # 命中来源分布（如 ["log", "doc"]）
    examples: List[str] = field(default_factory=list)  # 代表性高权重例句（最多保留 5 条）
