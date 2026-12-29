from typing import List, Dict, Tuple, Literal, Protocol, runtime_checkable
from .models import (
    Token, 
    CandidateUnit, 
    TargetLU, 
    ExtractionTask,
    UnknownLUQuery,
    LUJudgeDecision,
    MWEEntry
)

@runtime_checkable
class SyntacticParser(Protocol):
    """分词、词性标注与句法依存分析（本地 CPU 计算，保持同步）"""
    def parse(self, sentence: str) -> List[Token]: ...
    def parse_batch(self, sentences: List[str]) -> List[List[Token]]: ...

@runtime_checkable
class MWEJudge(Protocol):
    """外部 AI 多词表达（连续与非连续）合并判别协议（异步网络 I/O）"""
    async def judge_mwe(
        self,
        sentence: str,
        tokens: List[Token],
        candidate_indices: Tuple[int, ...],
        relation_hint: str,
    ) -> Tuple[bool, str]:
        """返回: (是否为有效 MWE, 合并后的主导词性 POS)"""
        ...

@runtime_checkable
class MWEMerger(Protocol):
    """连续与非连续多词表达合并（内部可能调用 MWEJudge，升级为异步）"""
    async def merge(self, sentence: str, tokens: List[Token]) -> List[CandidateUnit]: ...

@runtime_checkable
class LUJudge(Protocol):
    """外部 AI 激活词判别协议：支持批量判定未知词是否具备语义帧激发资格（异步网络 I/O）"""
    async def judge_batch(
        self, queries: List[UnknownLUQuery]
    ) -> Dict[Tuple[str, str], LUJudgeDecision]:
        """输入去重后的未知词列表，一次性返回映射字典"""
        ...

@runtime_checkable
class LUFilter(Protocol):
    """激活词过滤、剔除功能词与纯物理实体（内部批量调用 LUJudge，升级为异步）"""
    async def filter_targets(
        self,
        sentence: str,
        tokens: List[Token],
        candidates: List[CandidateUnit],
    ) -> List[TargetLU]: ...

    async def filter_targets_batch(
        self,
        batch_inputs: List[Tuple[str, List[Token], List[CandidateUnit]]],
    ) -> List[List[TargetLU]]: ...

@runtime_checkable
class LexiconProvider(Protocol):
    """旁路只读协议：内存字典查询，保持同步 O(1)"""
    def get_known_mwes(self) -> Dict[str, MWEEntry]: ...
    def get_active_lus(self) -> Dict[Tuple[str, str], str]: ...

@runtime_checkable
class LexiconUpdater(Protocol):
    """旁路协议：内存队列投递，保持同步非阻塞"""
    def enqueue_update(
        self,
        lexicon_type: Literal["MWE", "LU"],
        entry_key: str,
        metadata: dict,
        context_sentence: str,
    ) -> None: ...

@runtime_checkable
class TaskDispatcher(Protocol):
    """纯内存对象封装，保持同步"""
    def dispatch(self, sentence: str, target: TargetLU) -> ExtractionTask: ...
