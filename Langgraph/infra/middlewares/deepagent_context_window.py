# /infra/middlewares/deepagent_context_window.py
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.runtime import Runtime

logger = logging.getLogger(__name__)

_PREMATURE_MARKERS: tuple[str, ...] = (
    "先分发",
    "接下来我将",
    "接下来将",
    "下一步将",
    "下面开始",
    "准备调用",
    "现在并行启动",
    "分发子 agent",
    "分发一个子 agent",
    "并行启动",
    "完全未开始",
    "未完成",
    "中断点在",
)


def compact_tool_messages(
    messages: Sequence[BaseMessage],
    *,
    keep_recent: int = 12,
    tool_msg_threshold: int = 500,
) -> List[BaseMessage]:
    """
    执行轨迹滑动窗口压缩器：
    1. 永久保留头部锚点（SystemMessage + 首条 HumanMessage）；
    2. 永久保留尾部最近 keep_recent 条完整交互轨迹；
    3. 将中间早期历史中的超长 ToolMessage 原地折叠为精炼摘要（不破坏 tool_call_id 配对）。
    """
    msg_list = list(messages)
    if len(msg_list) <= keep_recent + 2:
        return msg_list

    head_end = 0
    for idx, m in enumerate(msg_list):
        head_end = idx + 1
        if isinstance(m, HumanMessage):
            break

    if len(msg_list) - head_end <= keep_recent:
        return msg_list

    head = msg_list[:head_end]
    middle = msg_list[head_end:-keep_recent]
    tail = msg_list[-keep_recent:]

    compacted_middle: List[BaseMessage] = []
    for msg in middle:
        if (
            isinstance(msg, ToolMessage)
            and isinstance(msg.content, str)
            and len(msg.content) > tool_msg_threshold
        ):
            preview = msg.content[:200].replace("\n", " ").strip()
            compacted_middle.append(
                ToolMessage(
                    content=(
                        f"[历史工具输出已折叠 | 原长 {len(msg.content)} 字符 | "
                        f"摘要: {preview}...（如需核对细节可重新读取）]"
                    ),
                    tool_call_id=msg.tool_call_id,
                    name=getattr(msg, "name", None),
                )
            )
        else:
            compacted_middle.append(msg)

    return [*head, *compacted_middle, *tail]


class DeepAgentContextWindowMiddleware(AgentMiddleware):
    """
    内层执行级上下文窗口、防早退硬拦截与轮次预算熔断中间件：
    1. 滑动窗口折叠：实时折叠早期冗余工具输出，保持推理速度恒定；
    2. 轮次硬熔断（max_rounds）：达到预算上限时物理剥离 tools=[]，强制模型立刻汇总交卷；
    3. 防早退硬拦截：处于多轮工具任务中却输出短文本/计划声明/触发 length 截断时，强制拉回工具调用循环。
    """

    def __init__(
        self,
        *,
        worker_name: str,
        keep_recent: int = 12,
        tool_msg_threshold: int = 500,
        enable_nudge: bool = True,
        max_rounds: Optional[int] = None,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._keep_recent = keep_recent
        self._tool_msg_threshold = tool_msg_threshold
        self._enable_nudge = enable_nudge
        self._max_rounds = max_rounds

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
        # 无状态精确计算当前独立图实例的真实轮次（彻底并发安全，多路 Subagent 互不干扰）
        current_round = sum(1 for m in raw_msgs if isinstance(m, AIMessage)) + 1

        compacted_msgs = compact_tool_messages(
            raw_msgs,
            keep_recent=self._keep_recent,
            tool_msg_threshold=self._tool_msg_threshold,
        )

        # 1. 代码级轮次预算硬熔断：达到上限时强制要求交卷，并物理清空返回中的任何残留 tool_calls
        if self._max_rounds is not None and current_round >= self._max_rounds:
            logger.warning(
                "[DeepAgentContextWindow:%s] 触发轮次硬熔断 (round=%d/%d)，强制交卷...",
                self._worker_name,
                current_round,
                self._max_rounds,
            )
            hard_stop = HumanMessage(
                content=(
                    f"[SYSTEM HARD STOP] 你已达到最大执行轮次上限（第 {current_round} 轮）。"
                    "禁止再调用任何工具！请立即基于目前已读取的全部信息，直接输出完整、结构化的最终汇总报告。"
                )
            )
            stop_resp = await handler(
                request.override(messages=[*compacted_msgs, hard_stop], tools=[])
            )
            last_ai = self._extract_last_ai_message(stop_resp)
            if last_ai is not None and getattr(last_ai, "tool_calls", None):
                last_ai.tool_calls = []
                if not str(getattr(last_ai, "content", "") or "").strip():
                    last_ai.content = "已达到探索轮次上限，以上为目前已收集的核心分析结果。"
            return stop_resp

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

        # 2. 代码级伪终止防早退硬拦截
        resp_meta = getattr(last_ai, "response_metadata", None) or {}
        finish_reason = str(resp_meta.get("finish_reason", "")).lower()
        content_str = str(getattr(last_ai, "content", "") or "").strip()
        has_tool_history = any(isinstance(m, ToolMessage) for m in raw_msgs)

        is_premature = (
            finish_reason == "length"
            or content_str.endswith((":", "："))
            or any(k in content_str for k in _PREMATURE_MARKERS)
            or (has_tool_history and len(content_str) < 1800)
        )
        if not is_premature:
            return resp

        logger.warning(
            "[DeepAgentContextWindow:%s] 拦截到伪终止 (finish_reason=%s, len=%d)，强制拉回工具调用循环...",
            self._worker_name,
            finish_reason,
            len(content_str),
        )
        nudge = HumanMessage(
            content=(
                "[SYSTEM] 任务尚未完成，检测到你未发起实际工具调用（或单轮输出参数过长被截断）。"
                "请勿输出任何说明文字，立即调用对应工具！若需派发多个子智能体，请分批并发（每批最多 3~4 个且精简参数）。"
            )
        )
        current_msgs = list(getattr(effective_request, "messages", None) or [])
        return await handler(effective_request.override(messages=[*current_msgs, last_ai, nudge]))
