# /infra/middlewares/deepagent_tool_sanitizer.py
"""向后兼容门面：实际实现已迁移至 infra.deepagent.middlewares.tool_sanitizer"""
from infra.deepagent.middlewares.tool_sanitizer import (
    DeepAgentToolSanitizerMiddleware,
    normalize_to_virtual_path,
)

__all__ = ["DeepAgentToolSanitizerMiddleware", "normalize_to_virtual_path"]
