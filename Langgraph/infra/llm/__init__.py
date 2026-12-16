# /infra/llm/__init__.py
from infra.llm.adapters import HybridLangChainAdapter, LangChainStructuredAdapter
from infra.llm.protocols import (
    InputSanitizerProtocol,
    ModelRecoveryContext,
    ModelRecoveryStrategyProtocol,
    OutputPostProcessorProtocol,
)
from infra.llm.registry import DEFAULT_MODEL_RECOVERY_ORDER, ModelRecoveryRegistry
from infra.llm.resilient_model import ResilientChatModel
from infra.llm.strategies import (
    BackupModelFailoverStrategy,
    ChunkedStructuredFallbackStrategy,
    DEFAULT_FAILOVER_EXCEPTIONS,
    L1StructuredJsonHealer,
    ToolCallChunkingNudgeStrategy,
    TransientGateway400RetryStrategy,
    Utf8ControlCharSanitizer,
    try_heal_structured_output,
)

__all__ = [
    "ResilientChatModel",
    "HybridLangChainAdapter",
    "LangChainStructuredAdapter",
    "ModelRecoveryRegistry",
    "DEFAULT_MODEL_RECOVERY_ORDER",
    "ModelRecoveryContext",
    "InputSanitizerProtocol",
    "OutputPostProcessorProtocol",
    "ModelRecoveryStrategyProtocol",
    "Utf8ControlCharSanitizer",
    "L1StructuredJsonHealer",
    "ChunkedStructuredFallbackStrategy",
    "ToolCallChunkingNudgeStrategy",
    "TransientGateway400RetryStrategy",
    "BackupModelFailoverStrategy",
    "DEFAULT_FAILOVER_EXCEPTIONS",
    "try_heal_structured_output",
]
