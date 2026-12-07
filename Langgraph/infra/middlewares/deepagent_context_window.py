# /infra/middlewares/deepagent_context_window.py
from __future__ import annotations

import logging
from typing import Awaitable, Callable, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

logger = logging.getLogger(__name__)

_PREMATURE_MARKERS: tuple[str, ...] = ("先分发", "接下来我将", "下面开始", "准备调用")


class DeepAgentContextWindowMiddleware(AgentMiddleware):
    """
    内层执行级上下文窗口与防早退中间件：
    1. 滑动窗口折叠：永久保留初始任务指令与最近 `keep_recent` 条工具轨迹，将中间早期长输出折叠为摘要；
    2. 伪终止续推：拦截模型因输出截断或仅输出过渡语而未发出 `tool_calls` 的假结束，自动注入续推提醒。
    """

    def __init__(
        self,
        *,
        worker_name: str,
        keep_recent: int = 12,
        tool_msg_threshold: int = 500,
        enable_nudge: bool = True,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._keep_recent = keep_recent
        self._tool_msg_threshold = tool_msg_threshold
        self._enable_nudge = enable_nudge

    def _compact_in_task_messages(self, messages: Sequence[BaseMessage]) -> List[BaseMessage]:
        msg_list = list(messages)
        if len(msg_list) <= self._keep_recent + 2:
            return msg_list

        head_end = 0
        for idx, m in enumerate(msg_list):
            head_end = idx + 1
            if isinstance(m, HumanMessage):
                break

        if len(msg_list) - head_end <= self._keep_recent:
            return msg_list

        head = msg_list[:head_end]
        middle = msg_list[head_end : -self._keep_recent]
        tail = msg_list[-self._keep_recent :]

        compacted_middle: List[BaseMessage] = []
        for msg in middle:
            if (
                isinstance(msg, ToolMessage)
                and isinstance(msg.content, str)
                and len(msg.content) > self._tool_msg_threshold
            ):
                preview = msg.content[:200].replace("\n", " ").strip()
                compacted_middle.append(
                    ToolMessage(
                        content=(
                            f"[历史工具输出已折叠 | 原长 {len(msg.content)} 字符 | "
                            f"前200字摘要: {preview}...（如需核对细节可重新读取）]"
                        ),
                        tool_call_id=msg.tool_call_id,
                        name=getattr(msg, "name", None),
                    )
                )
            else:
                compacted_middle.append(msg)

        return [*head, *compacted_middle, *tail]

    @staticmethod
    def _extract_last_ai_message(response: ModelResponse) -> Optional[AIMessage]:
        for attr in ("messages", "result"):
            seq = getattr(response, attr, None)
            if isinstance(seq, Sequence) and seq:
                last = seq[-1]
                if isinstance(last, AIMessage):
                    return last
        if isinstance(response, AIMessage):
            return response
        return None

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        raw_msgs = getattr(request, "messages", None) or []
        compacted_msgs = self._compact_in_task_messages(raw_msgs)
        effective_request = (
            request.override(messages=compacted_msgs)
            if compacted_msgs != list(raw_msgs)
            else request
        )

        resp = await handler(effective_request)
        if not self._enable_nudge:
            return resp

        last_ai = self._extract_last_ai_message(resp)
        if last_ai is None or getattr(last_ai, "tool_calls", None):
            return resp

        resp_meta = getattr(last_ai, "response_metadata", None) or {}
        finish_reason = str(resp_meta.get("finish_reason", "")).lower()
        content_str = str(getattr(last_ai, "content", "") or "").strip()

        is_premature = (
            finish_reason == "length"
            or content_str.endswith((":", "："))
            or any(k in content_str[-60:] for k in _PREMATURE_MARKERS)
        )
        if not is_premature:
            return resp

        logger.warning(
            "[DeepAgentContextWindow:%s] 检测到伪终止 (finish_reason=%s)，自动注入续推指令...",
            self._worker_name,
            finish_reason,
        )
        nudge = HumanMessage(
            content=(
                "[SYSTEM] 检测到你上一轮仅输出了过渡说明或输出被截断，尚未发起实际工具调用。"
                "请勿输出任何开场白，立即直接调用对应工具！若单批参数过长，请减少单轮并发数量（如每次并发 2~3 个）。"
            )
        )
        current_msgs = list(getattr(effective_request, "messages", None) or [])
        return await handler(effective_request.override(messages=[*current_msgs, last_ai, nudge]))
