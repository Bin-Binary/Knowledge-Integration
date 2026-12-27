"""FrameVault：框架语义知识底座引擎。

写侧（离线）KnowledgeBaseWriter 与读侧（在线）KnowledgeBaseReader 物理分离，经磁盘上的
三层归档（frames/ + lex_units/ + instances/）单向交接。引擎自身零 LLM、零第三方依赖。
"""
from .activation.engine import ActivationResult, FrameTopologyView, FrameSummary, KnowledgeBaseReader
from .config import EngineConfig, ScoreConfig, WriterConfig, patched, with_config
from .errors import (
    DuplicateTargetError,
    FrameInUseError,
    FrameLockedError,
    GateViolationError,
    InsufficientGoldenError,
    SchemaError,
    VaultError,
)
from .gates import Violation
from .ids import bound_anno_id, compute_source_id, unit_anno_id
from .integrity import HealthReport, verify_integrity
from .pipeline.cycle import CycleReport, SemanticModeler, run_cycle
from .pipeline.sources import (
    clean_log_line,
    units_from_code,
    units_from_config,
    units_from_doc,
    units_from_log,
)
from .pipeline.targeting import TargetCandidate, suggest_targets
from .projections import fold_template, generalize
from .schemas.enums import (
    BindStatus,
    DeletePolicy,
    FeTier,
    FrameState,
    NullInstantiation,
    RelationType,
    SourceKind,
)
from .schemas.frame import FrameDefinition, FrameElement, FrameRelation
from .schemas.instance import AnnotationDraft, InstanceRecord, NullFe, RawUnit, SourceMeta
from .schemas.spans import FeLabel, SpanLabel, TargetLabel, make_label
from .storage.rebuild import ProjectionReport
from .storage.transactions import TxReport, mutate_frame
from .writer import KnowledgeBaseWriter, LandReport, VaultStats

__version__ = "0.1.0"

__all__ = [
    "ActivationResult", "AnnotationDraft", "BindStatus", "CycleReport", "DeletePolicy", "DuplicateTargetError",
    "EngineConfig", "FeLabel", "FeTier", "FrameDefinition", "FrameElement", "FrameInUseError", "FrameLockedError",
    "FrameRelation", "FrameState", "FrameSummary", "FrameTopologyView", "GateViolationError", "HealthReport",
    "InsufficientGoldenError", "InstanceRecord", "KnowledgeBaseReader", "KnowledgeBaseWriter", "LandReport",
    "NullFe", "NullInstantiation", "ProjectionReport", "RawUnit", "RelationType", "SchemaError", "ScoreConfig",
    "SemanticModeler", "SourceKind", "SourceMeta", "SpanLabel", "TargetCandidate", "TargetLabel", "TxReport",
    "VaultError", "VaultStats", "Violation", "WriterConfig", "bound_anno_id", "clean_log_line", "compute_source_id",
    "fold_template", "generalize", "make_label", "mutate_frame", "patched", "run_cycle", "suggest_targets",
    "unit_anno_id", "units_from_code", "units_from_config", "units_from_doc", "units_from_log", "verify_integrity",
    "with_config",
]
