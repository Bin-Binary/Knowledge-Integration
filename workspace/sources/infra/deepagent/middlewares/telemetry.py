# /infra/deepagent/middlewares/telemetry.py
from __future__ import annotations

import json
import logging
import time
from typing import Any, Awaitable, Callable, Dict

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime

from infra.observability import emit_component_status

logger = logging.getLogger(__name__)


class DeepAgentTelemetryMiddleware(AgentMiddleware):
    """专职可观测性遥测中间件：记录推理轮次心跳与工具执行入参摘要/耗时/结果预览"""

    def __init__(self, *, worker_name: str, emit_telemetry: bool = True) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._emit_telemetry = emit_telemetry
        self._round_counter = 0

    @staticmethod
    def _format_tool_args_preview(tool_name: str, args: Any, max_len: int = 160) -> str:
        if not args:
            return ""
        if not isinstance(args, dict):
            raw = str(args).replace("\n", " ")
            return raw[:max_len] + ("..." if len(raw) > max_len else "")

        if tool_name == "task" or "subagent_type" in args:
            subagent = args.get("subagent_type", "subagent")
            desc = str(args.get("description") or args.get("prompt") or "").replace("\n", " ")
            preview = f"subagent={subagent}, task={desc}"
            return preview[:max_len] + ("..." if len(preview) > max_len else "")

        priority_keys = ("file_path", "path", "command", "pattern", "query", "doc_path", "action", "url")
        parts: list[str] = []
        for k in priority_keys:
            if k in args and args[k] not in (None, ""):
                val = str(args[k]).replace("\n", " ")
                if len(val) > 90:
                    val = val[:90] + "..."
                parts.append(f"{k}={val}")

        if not parts:
            try:
                dumped = json.dumps(args, ensure_ascii=False)
            except Exception:
                dumped = str(args)
            dumped = dumped.replace("\n", " ")
            return dumped[:max_len] + ("..." if len(dumped) > max_len else "")

        joined = ", ".join(parts)
        return joined[:max_len] + ("..." if len(joined) > max_len else "")

    @staticmethod
    def _format_result_preview(result: Any, max_len: int = 120) -> str:
        if result is None:
            return "None"
        raw = getattr(result, "content", result)
        text = str(raw).replace("\n", " ").strip()
        if not text:
            return "<empty>"
        return text[:max_len] + ("..." if len(text) > max_len else "")

    async def abefore_agent(self, state: AgentState, runtime: Runtime[Any]) -> None:
        _ = state, runtime
        self._round_counter = 0
        return None

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        self._round_counter += 1
        msg_count = len(getattr(request, "messages", None) or [])
        logger.info("[DeepAgent:%s] 🧠 LLM Round #%d (messages=%d)", self._worker_name, self._round_counter, msg_count)
        if self._emit_telemetry:
            emit_component_status(
                f"[{self._worker_name}] 第 {self._round_counter} 轮推理决策中 (上下文 {msg_count} 条消息)...",
                phase="llm_thinking",
            )
        return await handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[Any]],
    ) -> Any:
        tool_call = request.tool_call or {}
        tool_name = str(tool_call.get("name", "unknown_tool"))
        args_preview = self._format_tool_args_preview(tool_name, tool_call.get("args"))
        detail_suffix = f" ({args_preview})" if args_preview else ""

        start_ts = time.perf_counter()
        logger.info("[DeepAgent:%s] 🔧 Tool START: %s%s", self._worker_name, tool_name, detail_suffix)
        if self._emit_telemetry:
            emit_component_status(
                f"[{self._worker_name}] 正在调用工具: {tool_name}{detail_suffix}",
                phase="tool_running",
            )

        try:
            result = await handler(request)
            elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
            logger.info(
                "[DeepAgent:%s] ✅ Tool DONE: %s (%.0fms) -> %s",
                self._worker_name,
                tool_name,
                elapsed_ms,
                self._format_result_preview(result),
            )
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 工具完成: {tool_name} ({elapsed_ms:.0f}ms){detail_suffix}",
                    phase="tool_done",
                )
            return result
        except Exception as exc:
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt"):
                raise
            elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
            logger.warning(
                "[DeepAgent:%s] ❌ Tool FAILED: %s (%.0fms) | %s: %s",
                self._worker_name,
                tool_name,
                elapsed_ms,
                type(exc).__name__,
                exc,
            )
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 工具异常: {tool_name} ({elapsed_ms:.0f}ms) - {type(exc).__name__}",
                    phase="tool_error",
                )
            raise
