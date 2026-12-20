# /infra/deepagent/middlewares/telemetry.py
from __future__ import annotations

import json
import logging
import time
from typing import Any, Awaitable, Callable

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage
from langgraph.prebuilt.tool_node import ToolCallRequest

from infra.deepagent.middlewares.context_window import ROUND_BOX_VAR
from infra.observability import emit_component_status
from infra.observability.context_vars import bind_call_context, reset_call_context
from infra.exceptions import ProcessCulminationRelaySignal
logger = logging.getLogger(__name__)


class DeepAgentTelemetryMiddleware(AgentMiddleware):
    """专职可观测性遥测中间件：记录推理轮次心跳与工具执行入参摘要/耗时/结果预览"""

    def __init__(self, *, worker_name: str, emit_telemetry: bool = True) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._emit_telemetry = emit_telemetry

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

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        raw_msgs = getattr(request, "messages", None) or []
        ai_count = sum(1 for m in raw_msgs if isinstance(m, AIMessage))

        # 只读读取 ROUND_BOX_VAR（累加权唯一归属 DeepAgentContextWindowMiddleware），未累加前需 +1
        box = ROUND_BOX_VAR.get()
        round_num = max(box[0] + 1, ai_count + 1) if box is not None else (ai_count + 1)

        msg_count = len(raw_msgs)
        logger.info("[DeepAgent:%s] 🧠 LLM Round #%d (messages=%d)", self._worker_name, round_num, msg_count)
        # 为本次 LLM 调用绑定 branch/round，使 Token 遥测落痕可归因到具体步骤与轮次
        call_tokens = bind_call_context(self._worker_name, round_num)
        try:
            return await handler(request)
        finally:
            reset_call_context(call_tokens)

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
            return result
        except Exception as exc:
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt") or isinstance(
                exc, ProcessCulminationRelaySignal
            ):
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
            raise
