# infra/__init__.py
import os
os.environ.setdefault("PYTHONUTF8", "1")
from .observability import (
    bind_observability_context,
    reset_observability_context,
    setup_global_observability_logging,
    log_execution,
    emit_component_status,
)
from .adapters import (
    LangChainStructuredAdapter,
    HybridLangChainAdapter,
)
from .exceptions import (
    AgentBusinessError,
    LowConfidenceIntentError,
    StructuredOutputError,
    KnowledgePipelineError,
    ModelServiceUnavailableError,
    SkillAccessDeniedError,
)
from .backends import (
    BackendFactory,
    BackendProfile,
    GuardedFilesystemBackend,
    GuardedLocalSandboxBackend,
    WorkspacePathGuard,
)

from .skills import (
    SkillCatalog,
    DeepAgentSkillLoader,
)
from .mcp import (
    McpClientManager,
)
from .deepagent import (
    DeepWorkerSpec,
    DeepAgentWorkerRunner,
    DeepAgentRuntimeFactory,
    extract_chat_models,
)

__all__ = [
    # 观测组件
    "bind_observability_context",
    "reset_observability_context",
    "setup_global_observability_logging",
    "log_execution",
    "emit_component_status",
    # 模型适配
    "LangChainStructuredAdapter",
    "HybridLangChainAdapter",
    # 异常定义
    "AgentBusinessError",
    "LowConfidenceIntentError",
    "StructuredOutputError",
    "KnowledgePipelineError",
    "ModelServiceUnavailableError",
    "SkillAccessDeniedError",
    # DeepAgents 后端与运行时
    "BackendFactory",
    "BackendProfile",
    "GuardedFilesystemBackend",
    "GuardedLocalSandboxBackend",
    "WorkspacePathGuard",
    "DeepWorkerSpec",
    "DeepAgentWorkerRunner",
    "DeepAgentRuntimeFactory",
    "extract_chat_models",
    # 外部扩展 - 技能
    "SkillCatalog",
    "DeepAgentSkillLoader",
    # 外部扩展 - MCP
    "McpClientManager",
]
