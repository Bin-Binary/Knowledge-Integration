# /infra/deepagent/middlewares/context_window.py
from __future__ import annotations
import time
import contextvars
import logging
from typing import Any, Awaitable, Callable, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from infra.exceptions import ProcessCulminationRelaySignal
logger = logging.getLogger(__name__)

# 由 DeepAgentWorkerRunner.run() 在 graph.ainvoke() 之前初始化为 [0]，确保跨 LangGraph 节点共享同一引用
ROUND_BOX_VAR: contextvars.ContextVar[Optional[List[int]]] = contextvars.ContextVar(
    "deepagent_round_box", default=None
)

# D14 相位 2 动态轮次预算：由 DeepAgentWorkerRunner.apply_budget() 按计划解析结果注入，
# 优先级高于构造期静态档位，使预算卡可在不重建中间件的前提下逐任务生效。
ROUND_BUDGET_VAR: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "deepagent_round_budget", default=None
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

        max_rounds = ROUND_BUDGET_VAR.get()
        if max_rounds is None:
            max_rounds = self._max_rounds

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

        # 1. 最后一轮（round >= max_rounds）硬熔断：物理剥离 tools=[]，提取遗言后抛出接力熔断信号
        if max_rounds is not None and current_round >= max_rounds:
            logger.warning(
                "[DeepAgentContextWindow:%s] 触发最后一轮硬熔断 (round=%d/%d)，剥离工具提取进度并触发接力熔断...",
                self._worker_name,
                current_round,
                max_rounds,
            )
            hard_stop = HumanMessage(
                content=(
                    f"[SYSTEM HARD STOP] 你已到达最后一轮（第 {current_round}/{max_rounds} 轮），所有工具已禁用。"
                    "系统即将强制中断当前会话并开启下一棒干净上下文接力！"
                    "请立即输出结构化进度交接清单（明确列出：1.已落盘文件路径或MemoryRef；2.尚未完成的剩余任务），严禁编造已完成声明。"
                )
            )
            stop_resp = await handler(
                request.override(messages=[*compacted_msgs, hard_stop], tools=[])
            )
            last_ai = self._extract_last_ai_message(stop_resp)
            handover_text = (
                str(getattr(last_ai, "content", "") or "").strip()
                if last_ai is not None
                else ""
            ) or "到达轮次上限强制交接，请结合已有记忆与磁盘文件继续推进剩余任务。"

            # 由中间件强制抛出接力熔断异常，接管控制权交还给 DagTaskDispatcher！
            raise ProcessCulminationRelaySignal(
                branch_name=self._worker_name,
                trigger="TEMPORAL_TIMEOUT",
                culminated_at=time.time(),
                imprint_legacy={"forced_handover_summary": handover_text},
                risk_profile="PARAMETRIC_DYNAMIC",
            )

        # 2. 倒数第 2 轮（round == max_rounds - 1）：注入收口指令
        if (
            max_rounds is not None
            and max_rounds >= 2
            and current_round == max_rounds - 1
        ):
            logger.warning(
                "[DeepAgentContextWindow:%s] 触发倒数第二轮收口提醒 (round=%d/%d)...",
                self._worker_name,
                current_round,
                max_rounds,
            )
            offload_nudge = HumanMessage(
                content=(
                    f"[SYSTEM CHECKPOINT] 这是倒数第 2 轮（第 {current_round}/{max_rounds} 轮），下一轮将禁用所有工具并退场！"
                    "严禁继续扫描探索！已读取过的文件（含源码、skill 定义、registry.yaml、references 等）"
                    "严禁重复读取，请用 `memory__read_refs` 取已缓存结论。\n"
                    "请根据当前剩余工作量二选一收口：\n"
                    "【情况 A：剩余文件/动作本轮能全部写完】\n"
                    "  1. 立即调用 `write_file` 完成落盘，并通过内置 `ls` 或 `glob` 确认目标文件已生成；\n"
                    "  2. 立即调用 `cybernetics__culminate_process(trigger='TARGET_ACHIEVED', "
                    "imprint_legacy={'verified_files': [...], 'key_findings': ...})`，"
                    "声明目标已达成，触发系统收卷归档，无需等待下一轮硬熔断！\n"
                    "【情况 B：任务过于庞大，本轮绝对写不完】\n"
                    "  1. 若本轮已写入部分文件，先调用内置 `ls` / `glob` 核实实际已落盘文件清单（严禁凭记忆编造）；\n"
                    "  2. 立即调用 `cybernetics__culminate_process(trigger='TEMPORAL_TIMEOUT', "
                    "imprint_legacy={'verified_files': [...], 'remaining_todos': [...], 'key_findings': ...})`，"
                    "触发系统自动开启下一棒全新上下文接力完成剩余工作！"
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
