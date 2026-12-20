# /components/internal_knowledge/__init__.py
"""域内知识库构建组件（框架语义层）对外统一门面。"""
from components.internal_knowledge.protocols import InternalKnowledgeEngineProtocol
from components.internal_knowledge.schemas.frame import (
    FrameDefinition,
    FrameElement,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import (
    PipelineEnvelope,
    StorageReceipt,
)
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.factory import (
    build_knowledge_config,
    build_runtime_memory,
    create_default_knowledge_engine,
)
from components.internal_knowledge.internal_knowledge_engine import InternalKnowledgeEngine
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage
from components.internal_knowledge.storage.framenet_seeder import materialize_native_frame

__all__ = [
    "InternalKnowledgeEngine",
    "FrameDefinition",
    "FrameElement",
    "FrameOutgoingRelation",
    "FrameRelationType",
    "FrameVaultStorage",
    "Information",
    "InternalKnowledgeEngineProtocol",
    "PipelineEnvelope",
    "SourceScheme",
    "SourceURI",
    "StorageReceipt",
    "build_knowledge_config",
    "build_runtime_memory",
    "create_default_knowledge_engine",
    "materialize_native_frame",
]