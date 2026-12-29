# 1. 五大原子能力执行器 (供上层图节点或工作流自由调度)
from .routing import CandidateRouter
from .resolution import (
    FrameDisambiguator,
    FrameSplitter,
    FrameSynthesizer,
)
from .commitment import InstanceCommitter

# 2. 仓储防腐适配器
from .adapters import (
    FrameRepositoryAdapter,
    InstanceRepositoryAdapter,
)

# 3. 核心领域数据模型
from .domain.models import (
    FrameStatus,
    TaskBindStatus,
    FrameRelationType,
    TextSpan,
    FrameElementDef,
    FrameRelation,
    RoleExtraction,
    FrameObj,
    InstanceRecord,
    TaskSkeleton,
    IncomingFrameRelation,
    REVERSE_RELATION_LABELS,
    FrameTopologyView,
    DiffusedFrameContext,
)

# 4. 依赖倒置协议 (SPI)
from .domain.protocols import (
    FrameProvider,
    FrameUpdater,
    InstanceWriter,
    InstanceReader,
    MatchDecisionType,
    MatchJudgeResult,
    FrameMatchJudge,
    FrameCreator,
    RoleExtractor,
)

# 5. 读侧查询组件
from .query import (
    FrameTopologyExplorer,
    InstanceRetriever,
)

__all__ = [
    # 1. 五大原子能力执行器
    "CandidateRouter",
    "FrameDisambiguator",
    "FrameSplitter",
    "FrameSynthesizer",
    "InstanceCommitter",
    # 2. 仓储防腐适配器
    "FrameRepositoryAdapter",
    "InstanceRepositoryAdapter",
    # 3. 核心领域数据模型
    "FrameStatus",
    "TaskBindStatus",
    "FrameRelationType",
    "TextSpan",
    "FrameElementDef",
    "FrameRelation",
    "RoleExtraction",
    "FrameObj",
    "InstanceRecord",
    "TaskSkeleton",
    "IncomingFrameRelation",
    "REVERSE_RELATION_LABELS",
    "FrameTopologyView",
    "DiffusedFrameContext",
    # 4. 依赖倒置协议 (SPI)
    "FrameProvider",
    "FrameUpdater",
    "InstanceWriter",
    "InstanceReader",
    "MatchDecisionType",
    "MatchJudgeResult",
    "FrameMatchJudge",
    "FrameCreator",
    "RoleExtractor",
    # 5. 读侧查询组件
    "FrameTopologyExplorer",
    "InstanceRetriever",
]
