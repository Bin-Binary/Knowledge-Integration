# /infra/deepagent/middlewares/__init__.py
from __future__ import annotations

from typing import Optional

from langchain.agents.middleware import AgentMiddleware

from infra.deepagent.middlewares.bridge import (
    DeepAgentExecutionError,
    DeepAgentGuardMiddleware,
    map_deepagent_exception,
)
from infra.deepagent.middlewares.context_window import (
    DeepAgentContextWindowMiddleware,
    compact_tool_messages,
)
from infra.deepagent.middlewares.read_cache import DeepAgentReadCacheMiddleware
from infra.deepagent.middlewares.registry import (
    DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER,
    DeepAgentMiddlewareRegistry,
    MiddlewareBuildContext,
)
from infra.deepagent.middlewares.telemetry import DeepAgentTelemetryMiddleware
from infra.deepagent.middlewares.tool_sanitizer import (
    DeepAgentToolSanitizerMiddleware,
    normalize_to_virtual_path,
)


@DeepAgentMiddlewareRegistry.register("guard")
def _build_guard(ctx: MiddlewareBuildContext) -> AgentMiddleware:
    return DeepAgentGuardMiddleware(
        worker_name=ctx.scoped_name,
        sanitizer=ctx.sanitizer,
        exception_mapper=ctx.exception_mapper,
    )


@DeepAgentMiddlewareRegistry.register("telemetry")
def _build_telemetry(ctx: MiddlewareBuildContext) -> AgentMiddleware:
    return DeepAgentTelemetryMiddleware(
        worker_name=ctx.scoped_name,
        emit_telemetry=ctx.spec.enable_telemetry,
    )


@DeepAgentMiddlewareRegistry.register("context_window")
def _build_context_window(ctx: MiddlewareBuildContext) -> Optional[AgentMiddleware]:
    if not ctx.spec.enable_in_task_compaction:
        return None
    return DeepAgentContextWindowMiddleware(
        worker_name=ctx.scoped_name,
        keep_recent=ctx.spec.in_task_keep_recent,
        tool_msg_threshold=ctx.spec.tool_msg_threshold,
        max_rounds=ctx.max_rounds,
        disable_subagents=not bool(ctx.spec.internal_subagents),
        max_context_bytes=ctx.spec.max_context_bytes,
        baseline_ttl_seconds=dict(ctx.spec.baseline_ttl_seconds),
    )


@DeepAgentMiddlewareRegistry.register("tool_sanitizer")
def _build_tool_sanitizer(ctx: MiddlewareBuildContext) -> Optional[AgentMiddleware]:
    if not ctx.effective_ws:
        return None
    return DeepAgentToolSanitizerMiddleware(workspace_root=ctx.effective_ws)


@DeepAgentMiddlewareRegistry.register("read_cache")
def _build_read_cache(ctx: MiddlewareBuildContext) -> AgentMiddleware:
    return DeepAgentReadCacheMiddleware(
        worker_name=ctx.scoped_name,
        workspace_root=ctx.effective_ws,
        max_read_file_chars=ctx.spec.max_read_file_chars,
        max_parallel_reads=ctx.spec.max_parallel_reads,
        enable_cache=ctx.spec.enable_read_cache,
    )


__all__ = [
    "DeepAgentMiddlewareRegistry",
    "MiddlewareBuildContext",
    "DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER",
    "DeepAgentExecutionError",
    "DeepAgentGuardMiddleware",
    "map_deepagent_exception",
    "DeepAgentContextWindowMiddleware",
    "compact_tool_messages",
    "DeepAgentTelemetryMiddleware",
    "DeepAgentToolSanitizerMiddleware",
    "normalize_to_virtual_path",
    "DeepAgentReadCacheMiddleware",
]