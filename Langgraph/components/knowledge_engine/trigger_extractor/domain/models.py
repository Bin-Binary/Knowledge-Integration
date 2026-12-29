from dataclasses import dataclass, field
from typing import List, Tuple, Literal, Optional


@dataclass(frozen=True)
class CharSpan:
    """原句中的精确字符起止坐标 [start, end)"""
    start: int
    end: int

    def __post_init__(self):
        if self.start < 0 or self.end <= self.start:
            raise ValueError(f"非法的字符跨度区间: [{self.start}, {self.end})")

    def extract_from(self, sentence: str) -> str:
        if self.end > len(sentence):
            raise IndexError(f"跨度 [{self.start}, {self.end}) 超出句子长度 {len(sentence)}")
        return sentence[self.start:self.end]

    def __repr__(self) -> str:
        return f"[{self.start}, {self.end})"


@dataclass(frozen=True)
class Token:
    """分词，带绝对字符跨度与句法依存的基础词元"""
    index: int
    text: str
    pos: str                 # 归一化词性: VERB, NOUN, ADJ, ADV, ADP(介词), PART(助词), CCONJ(连词) 等
    span: CharSpan
    head_index: int          # 句法依存父节点 index (-1 表示 ROOT)
    dep_rel: str             # 句法依存关系: root, nsubj, obj, compound:vc, advmod 等

@dataclass(frozen=True)
class MWEEntry:
    """MWE 词表条目"""
    pattern_key: str         # 连续词如 "勾勒出"；非连续模板如 "进行+旋转"
    pos: str                 # 合并后的主导词性，如 "VERB"
    is_contiguous: bool = True


@dataclass(frozen=True)
class CandidateUnit:
    """多词表达（MWE）合并后的粗候选单元"""
    surface_form: str        # 表面词形，如 "勾勒出" 或非连续 "进行...旋转"
    spans: Tuple[CharSpan, ...]  # 支持连续单段或非连续多段坐标
    pos: str                 # 合并后的主导词性
    is_mwe: bool             # 是否为多词表达合并产物
    token_indices: Tuple[int, ...]


@dataclass(frozen=True)
class UnknownLUQuery:
    """待 AI 判定的未知候选词上下文封装"""
    query_key: Tuple[str, str]    # (surface_form, pos)，用于批内去重
    surface_form: str
    pos: str
    context_sentence: str
    dep_rel: str                  # 核心词在句中的依存关系，辅助大模型判断（如 nsubj, obj, root）

@dataclass(frozen=True)
class LUJudgeDecision:
    """AI 判别器返回的语义帧激发资格结论"""
    is_evoking_frame: bool        # True=有效激活词(事件/动作/属性)；False=纯物理实体或无效修饰词
    canonical_lu: Optional[str]   # 若为 True，返回归一化词元标识，如 "倾斜.n"
    category: str                 # 分类标签: "ACTION_VERB" | "EVENT_NOUN" | "PROPERTY_ADJ" | "PHYSICAL_ENTITY" | "NOISE"

@dataclass(frozen=True)
class TargetLU:
    """过滤后的有效目标激活词"""
    canonical_lu: str        # 规范化词元标识，如 "勾勒出.v"、"倾斜.n"
    surface_form: str
    spans: Tuple[CharSpan, ...]
    pos: str
    is_mwe: bool

@dataclass(frozen=True)
class ExtractionTask:
    """原始句子 + 目标词（包含目标词的跨度（Span）），供隔离单个目标跨度的下游抽取任务消费"""
    task_id: str
    sentence: str            # 完整自然语言原句（保留完整句法上下文）
    target: TargetLU         # 本次任务唯一激活的语义锚点
