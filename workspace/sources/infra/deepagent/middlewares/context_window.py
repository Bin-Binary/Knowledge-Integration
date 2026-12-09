# /infra/deepagent/middlewares/context_window.py
from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

logger = logging.getLogger(__name__)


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


def _extract_latest_todos(messages: Sequence[BaseMessage]) -> List[Dict[str, Any]]:
    """
    从消息轨迹中提取最新一次 `write_todos` 检查点状态列表：
    优先读取最近一次 AIMessage.tool_calls 中的 `write_todos` 入参（最完整结构化），
    若无则尝试解析最近一条 `write_todos` ToolMessage 载荷。
    """
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            for tc in reversed(getattr(msg, "tool_calls", None) or []):
                if tc.get("name") == "write_todos":
                    args = tc.get("args") or {}
                    todos = args.get("todos")
                    if isinstance(todos, list):
                        return [t for t in todos if isinstance(t, dict)]
        elif isinstance(msg, ToolMessage) and getattr(msg, "name", None) == "write_todos":
            raw = str(msg.content or "").strip()
            if raw.startswith("{") or raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict) and isinstance(parsed.get("todos"), list):
                        return [t for t in parsed["todos"] if isinstance(t, dict)]
                    if isinstance(parsed, list):
                        return [t for t in parsed if isinstance(t, dict)]
                except Exception:
                    pass
    return []


class DeepAgentContextWindowMiddleware(AgentMiddleware):
    """
    内层执行级上下文窗口、检查点完成度门禁与两段式轮次预算熔断中间件：
    1. 滑动窗口折叠：实时折叠早期冗余工具输出，保持推理速度恒定；
    2. 倒数第 2 轮（max_rounds - 1）直写轨道一引导：提醒停止探索，立即调用 `memory__store_note`
       将本步原始产物直写轨道一（WorkingMemoryEngine）生成 MemoryRef（若本步涉及目标文件修改则同步落盘）；
    3. 最后一轮（max_rounds）硬熔断：物理剥离 tools=[]，强制直接输出最终结论并退场；
    4. 基于检查点（write_todos）的确定性防早退门禁：
       - 若未创建内部 todos 检查点列表，允许随时正常早退；
       - 若已创建 todos 检查点列表，检查是否全部 status == "completed"；若有未完成项则拉回继续执行。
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
        current_round = sum(1 for m in raw_msgs if isinstance(m, AIMessage)) + 1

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

        # 2. 倒数第 2 轮（round == max_rounds - 1）：注入直写轨道一（WorkingMemoryEngine）指令，防止最后一轮未落盘被退场
        if (
            self._max_rounds is not None
            and self._max_rounds >= 2
            and current_round == self._max_rounds - 1
        ):
            logger.warning(
                "[DeepAgentContextWindow:%s] 触发倒数第二轮轨道一外置提醒 (round=%d/%d)...",
                self._worker_name,
                current_round,
                self._max_rounds,
            )
            offload_nudge = HumanMessage(
                content=(
                    f"[SYSTEM CHECKPOINT] 这是倒数第 2 轮（第 {current_round}/{self._max_rounds} 轮），下一轮将禁用所有工具并退场！"
                    "严禁继续扫描探索！请立即执行以下收口动作：\n"
                    "1. 调用 `memory__store_note` 将本步收集到的原始探索切片、代码分析或执行产物直写轨道一（WorkingMemoryEngine），获取轻量 `MemoryRef` 句柄；\n"
                    "2. 若本步任务要求创建或修改目标文件且尚未写入，请在本轮同步调用 `write_file` / `edit_file` 完成落盘；\n"
                    "3. 更新检查点状态并在下一轮（或本轮完成后）交卷退场。"
                )
            )
            effective_request = request.override(messages=[*compacted_msgs, offload_nudge])
        else:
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

        # 3. 确定性检查点门禁：仅检查 write_todos 中的 steps/todos 是否全部标记为 completed
        resp_meta = getattr(last_ai, "response_metadata", None) or {}
        finish_reason = str(resp_meta.get("finish_reason", "")).lower()

        # 若因输出长度被截断，拉回继续完成
        if finish_reason == "length":
            nudge = HumanMessage(
                content="[SYSTEM] 上一轮输出因长度上限被截断，请精简单次参数后继续调用工具完成剩余动作。"
            )
            current_msgs = list(getattr(effective_request, "messages", None) or [])
            return await handler(effective_request.override(messages=[*current_msgs, last_ai, nudge]))

        todos = _extract_latest_todos([*raw_msgs, last_ai])
        if not todos:
            # 未创建多步检查点列表，属于极简原子单步，允许随时正常早退交卷
            return resp

        incomplete = [
            t for t in todos if str(t.get("status", "")).lower() != "completed"
        ]
        if not incomplete:
            # 所有检查点步骤均已标记为 completed，放行交卷退场
            return resp

        pending_desc = "; ".join(
            f"[{t.get('status', 'pending')}] {t.get('content', '')}" for t in incomplete[:5]
        )
        logger.warning(
            "[DeepAgentContextWindow:%s] 检查点门禁拦截早退：仍有 %d/%d 个检查点未标记 completed (%s)，拉回执行循环...",
            self._worker_name,
            len(incomplete),
            len(todos),
            pending_desc,
        )
        nudge = HumanMessage(
            content=(
                f"[SYSTEM CHECKPOINT GATE] 检测到你建立的检查点列表仍有 {len(incomplete)} 项未标记为 `completed`：{pending_desc}。\n"
                "请立即继续执行剩余任务，并在完成后同步调用 `write_todos` 将对应步骤标记为 `completed` 后再结束交卷！"
            )
        )
        current_msgs = list(getattr(effective_request, "messages", None) or [])
        return await handler(effective_request.override(messages=[*current_msgs, last_ai, nudge]))
