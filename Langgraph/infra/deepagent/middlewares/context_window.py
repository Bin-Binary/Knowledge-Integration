# /infra/deepagent/middlewares/context_window.py
from __future__ import annotations

import contextvars
import logging
from typing import Any, Awaitable, Callable, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

logger = logging.getLogger(__name__)

# 由 DeepAgentWorkerRunner.run() 在 graph.ainvoke() 之前初始化为 [0]，确保跨 LangGraph 节点共享同一引用
ROUND_BOX_VAR: contextvars.ContextVar[Optional[List[int]]] = contextvars.ContextVar(
    "deepagent_round_box", default=None
)


def compact_tool_messages(
    messages: Sequence[BaseMessage],
    *,
    keep_recent: int = 12,
    tool_msg_threshold: int = 500,
) -> List[BaseMessage]:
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
    """内层执行级上下文窗口与两段式轮次预算熔断中间件"""

    def __init__(
        self,
        *,
        worker_name: str,
        keep_recent: int = 12,
        tool_msg_threshold: int = 500,
        enable_nudge: bool = True,
        max_rounds: Optional[int] = None,
        disable_subagents: bool = False,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._keep_recent = keep_recent
        self._tool_msg_threshold = tool_msg_threshold
        self._enable_nudge = enable_nudge
        self._max_rounds = max_rounds
        self._disable_subagents = disable_subagents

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
        ai_count = sum(1 for m in raw_msgs if isinstance(m, AIMessage))

        raw_tools = list(getattr(request, "tools", None) or [])
        filtered_tools = (
            [t for t in raw_tools if getattr(t, "name", None) != "task"]
            if self._disable_subagents
            else raw_tools
        )

        box = ROUND_BOX_VAR.get()
        if box is not None:
            box[0] += 1
            current_round = max(box[0], ai_count + 1)
        else:
            current_round = ai_count + 1

        compacted_msgs = compact_tool_messages(
            raw_msgs,
            keep_recent=self._keep_recent,
            tool_msg_threshold=self._tool_msg_threshold,
        )

        # 1. 最后一轮（round >= max_rounds）硬熔断：物理剥离 tools=[]，强制交卷退场
        if self._max_rounds is not None and current_round >= self._max_rounds:
            logger.warning(
                "[DeepAgentContextWindow:%s] 触发最后一轮硬熔断 (round=%d/%d)，剥离工具并强制交卷退场...",
                self._worker_name,
                current_round,
                self._max_rounds,
            )
            hard_stop = HumanMessage(
                content=(
                    f"[SYSTEM HARD STOP] 你已到达最后一轮（第 {current_round}/{self._max_rounds} 轮），所有工具已禁用。"
                    "请立即输出结构化最终执行结论（包含已生成的 `MemoryRef: info_xxx` 句柄与已落盘文件路径），完成本步交卷退场。"
                )
            )
            stop_resp = await handler(
                request.override(messages=[*compacted_msgs, hard_stop], tools=[])
            )
            last_ai = self._extract_last_ai_message(stop_resp)
            if last_ai is not None:
                if getattr(last_ai, "tool_calls", None):
                    last_ai.tool_calls = []
                if not str(getattr(last_ai, "content", "") or "").strip():
                    last_ai.content = "已到达执行轮次上限，以上为本步骤已沉淀的核心结果与记忆引用。"
            return stop_resp

        # 2. 倒数第 2 轮（round == max_rounds - 1）：注入收口指令
        if (
            self._max_rounds is not None
            and self._max_rounds >= 2
            and current_round == self._max_rounds - 1
        ):
            logger.warning(
                "[DeepAgentContextWindow:%s] 触发倒数第二轮收口提醒 (round=%d/%d)...",
                self._worker_name,
                current_round,
                self._max_rounds,
            )
            offload_nudge = HumanMessage(
                content=(
                    f"[SYSTEM CHECKPOINT] 这是倒数第 2 轮（第 {current_round}/{self._max_rounds} 轮），下一轮将禁用所有工具并退场！"
                    "严禁继续扫描探索！请立即执行以下收口动作：\n"
                    "1. 调用 `memory__store_note` 将本步收集到的分析结论直写轨道一，获取 `MemoryRef` 句柄；\n"
                    "2. 若本步任务要求创建或修改目标文件且尚未写入，请在本轮同步调用 `write_file` 完成落盘；\n"
                    "3. 下一轮直接交卷退场。"
                )
            )
            effective_request = request.override(
                messages=[*compacted_msgs, offload_nudge],
                tools=filtered_tools,
            )
        else:
            needs_override = (compacted_msgs != list(raw_msgs)) or (
                len(filtered_tools) != len(raw_tools)
            )
            effective_request = (
                request.override(messages=compacted_msgs, tools=filtered_tools)
                if needs_override
                else request
            )


        resp = await handler(effective_request)
        if not self._enable_nudge:
            return resp

        last_ai = self._extract_last_ai_message(resp)
        if last_ai is None or getattr(last_ai, "tool_calls", None):
            return resp

        resp_meta = getattr(last_ai, "response_metadata", None) or {}
        if str(resp_meta.get("finish_reason", "")).lower() == "length":
            nudge = HumanMessage(
                content="[SYSTEM] 上一轮输出因长度上限被截断，请精简单次参数后继续调用工具完成剩余动作。"
            )
            current_msgs = list(getattr(effective_request, "messages", None) or [])
            return await handler(effective_request.override(messages=[*current_msgs, last_ai, nudge]))

        return resp
