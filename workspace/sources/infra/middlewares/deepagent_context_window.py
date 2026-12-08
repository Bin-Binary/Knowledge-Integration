# /infra/middlewares/deepagent_context_window.py
"""向后兼容门面：实际实现已迁移至 infra.deepagent.middlewares.context_window"""
from infra.deepagent.middlewares.context_window import (
    DeepAgentContextWindowMiddleware,
    compact_tool_messages,
)

__all__ = ["DeepAgentContextWindowMiddleware", "compact_tool_messages"]
