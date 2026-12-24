"""语料蒸馏层核心数据模型：屏蔽日志、文档、代码、配置四类异构源的形态差异。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Literal, Optional, Tuple

SourceKind = Literal["log", "doc", "code", "config"]


@dataclass(frozen=True)
class DistilledUnit:
    """跨源统一蒸馏单元（Stage 1 标准化输出 -> 映射为 Information）

    weight 与 freq 语义严格分离，禁止混用：
      * weight：排序/重要性权重（log 恒为 1.0；doc 为位置权重 50/25/15/4；code/config 为级别权重）
      * freq  ：该模板/句子在源批次内的真实出现次数（doc/code/config 恒为 1）

    info_id / line_no / span 构成证据句柄：text 是泛化模板，逐字原文由
    information/<info_id>.md 的 line_no 行（或 span 字符区间）水合还原。
    """

    text: str             # 清洗并变量泛化后的高纯度单句/事件模板
    weight: float         # 排序/重要性权重（非出现次数）
    source_kind: SourceKind  # 来源类别标识（log / doc / code / config）
    freq: int = 1         # 真实出现次数（日志为模板聚合频次，其余恒为 1）
    info_id: str = ""     # 源信息单元标识（对应 information/<info_id>.md）
    line_no: int = 0      # 源文件行号锚点（1-based，0 表示不可定位）
    span: Optional[Tuple[int, int]] = None  # 源文本字符区间 [start, end)（doc 为源行区间），不可定位时 None


@dataclass(frozen=True)
class CandidateLU:
    """候选词元种子对象（Stage 2 标准化输出 -> 供 Stage 3 AI 聚类生成 Frame & LexUnit）"""

    lu: str               # 归一化词元名（如 download.v, arch_mismatch.n, 架构错配.n）
    category: str         # 句法/语义类别（Core_Verb, Event_Noun, State_Adj, MWE_*, CJK_Term）
    weighted_freq: int    # 跨源累计加权总分
    sources: List[str] = field(default_factory=list)   # 命中来源分布（如 ["log", "doc"]）
    examples: List[str] = field(default_factory=list)  # 代表性高权重例句（最多保留 5 条）