# 1. 独立原子能力实现 (供上层图节点或工作流自由编排)
from .steps import (
    HanLPSyntacticParser,
    SpacySyntacticParser,
    HybridMWEMerger,
    HybridLUFilter,
    DirectTaskDispatcher,
)

# 2. 核心领域数据模型
from .domain.models import (
    CharSpan,
    Token,
    CandidateUnit,
    TargetLU,
    ExtractionTask,
    MWEEntry,
    UnknownLUQuery,
    LUJudgeDecision,
)

# 3. 依赖倒置协议 (SPI)
from .domain.protocols import (
    SyntacticParser,
    MWEMerger,
    LUFilter,
    LexiconProvider,
    LexiconUpdater,
    TaskDispatcher,
    MWEJudge,
    LUJudge,
)

__all__ = [
    # 1. 独立原子能力实现
    "HanLPSyntacticParser",
    "SpacySyntacticParser",
    "HybridMWEMerger",
    "HybridLUFilter",
    "DirectTaskDispatcher",
    # 2. 核心领域数据模型
    "CharSpan",
    "Token",
    "CandidateUnit",
    "TargetLU",
    "ExtractionTask",
    "MWEEntry",
    "UnknownLUQuery",
    "LUJudgeDecision",
    # 3. 依赖倒置协议 (SPI)
    "SyntacticParser",
    "MWEMerger",
    "LUFilter",
    "LexiconProvider",
    "LexiconUpdater",
    "TaskDispatcher",
    "MWEJudge",
    "LUJudge",
]
