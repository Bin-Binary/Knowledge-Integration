"""全引擎共享枚举与派生常量。落盘一律写 value，读写两侧共用同一套取值。"""
from enum import Enum


class FrameState(str, Enum):
    """场景层生命周期状态机：DRAFT -> ACTIVE -> MUTATING/BACKFILLING -> ACTIVE。"""

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    MUTATING = "MUTATING"
    BACKFILLING = "BACKFILLING"
    DEPRECATED = "DEPRECATED"


LOCKED_STATES = frozenset({FrameState.MUTATING, FrameState.BACKFILLING})
READABLE_STATES = frozenset({FrameState.ACTIVE})


class BindStatus(str, Enum):
    """实例层绑定状态机，与场景层状态不同名、不共用。"""

    CREATED = "Created"
    IN_PROGRESS = "In_Progress"
    FINISHED_INITIAL = "Finished_Initial"
    VERIFIED = "Verified"
    REJECTED = "Rejected"


class FeTier(str, Enum):
    """框架元素三级分类。"""

    CORE = "Core"
    PERIPHERAL = "Peripheral"
    EXTRA_THEMATIC = "Extra-Thematic"


class NullInstantiation(str, Enum):
    """零实例化三枚举。"""

    CNI = "CNI"
    DNI = "DNI"
    INI = "INI"


class RelationType(str, Enum):
    """8 种主动正向框架关系，仅存于起点框架，反向边由加载期内存推导。"""

    INHERITS_FROM = "Inherits from"
    USES = "Uses"
    SUBFRAME_OF = "Subframe of"
    PRECEDES = "Precedes"
    PERSPECTIVE_ON = "Perspective on"
    CAUSATIVE_OF = "Is Causative of"
    INCHOATIVE_OF = "Is Inchoative of"
    SEE_ALSO = "See also"


DAG_RELATION_TYPES = frozenset(
    {RelationType.INHERITS_FROM, RelationType.SUBFRAME_OF, RelationType.PERSPECTIVE_ON}
)
DIFFUSION_TYPES = frozenset(RelationType) - {RelationType.SEE_ALSO}


class SourceKind(str, Enum):
    """异构原始数据源类型，决定 Stage 0 的准入规则。"""

    LOG = "LOG"
    DOC = "DOC"
    CODE = "CODE"
    CONFIG = "CONFIG"


class DeletePolicy(str, Enum):
    """被引用框架删除的级联策略。"""

    RESTRICT = "RESTRICT"
    REPARENT = "REPARENT"
    PRUNE_EDGES = "PRUNE_EDGES"
