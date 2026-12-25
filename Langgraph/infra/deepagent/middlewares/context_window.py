# /infra/deepagent/middlewares/context_window.py
from __future__ import annotations

import contextvars
import json
import logging
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from infra.cybernetics.activity import BaseGovernorActivity
from infra.cybernetics.models import CognitiveProcessSnapshot, ReducedEventSnapshot
from infra.cybernetics.pipeline import dimension_stripping_phase
from infra.cybernetics.protocol import ControlRiskProfile, CulminationTrigger, OperationalMotive
from infra.deepagent.middlewares.compaction import (
    BASELINE_SNAPSHOT_PREFIX, compact_tool_messages, estimate_message_bytes,
    extract_imprint_from_messages, partition_messages_safely,
)
from infra.deepagent.middlewares.prompts import (
    TRUNCATION_NUDGE_PROMPT, build_hard_stop_prompt, build_offload_nudge_prompt,
)
from infra.exceptions import ProcessCulminationRelaySignal

logger = logging.getLogger(__name__)

# 由 DeepAgentWorkerRunner.run() 在 graph.ainvoke() 之前初始化为 [0]，确保跨 LangGraph 节点共享同一引用
ROUND_BOX_VAR: contextvars.ContextVar[Optional[List[int]]] = contextvars.ContextVar(
    "deepagent_round_box", default=None
)
# D14 相位 2 动态轮次预算：由 DeepAgentWorkerRunner.apply_budget() 注入，优先于构造期静态档位
ROUND_BUDGET_VAR: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "deepagent_round_budget", default=None
)
# D14 相位 2 动态上下文体积预算：由 DeepAgentWorkerRunner.apply_budget() 注入，优先于构造期静态档位
CONTEXT_BYTES_BUDGET_VAR: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "deepagent_context_bytes_budget", default=None
)
# 控制论闭环事件在协程级流转：严禁把事件状态挂到 self 上（中间件实例会被多任务并发共享）
LAST_EVENT_VAR: contextvars.ContextVar[Optional[ReducedEventSnapshot]] = contextvars.ContextVar(
    "deepagent_last_event", default=None
)
# 控熵遥测：由 Runner 注入 [峰值字节, 折叠消息总数]，供成本归因取数，禁止挂 self
CONTEXT_STATS_VAR: contextvars.ContextVar[Optional[List[int]]] = contextvars.ContextVar(
    "deepagent_context_stats", default=None
)

# 相位阈值：探索期放宽 1.5 倍，执行期按基线，收口期收紧至 0.75 倍
EXPLORATION_PHASE_RATIO = 0.35
CONSOLIDATION_PHASE_RATIO = 0.70
EXPLORATION_LIMIT_FACTOR = 1.5
CONSOLIDATION_LIMIT_FACTOR = 0.75


class DeepAgentContextWindowMiddleware(AgentMiddleware):
    """内层执行级上下文窗口与两段式轮次预算熔断中间件"""

    def __init__(self, *, worker_name: str, keep_recent: int = 12, tool_msg_threshold: int = 4096,
                 enable_nudge: bool = True, max_rounds: Optional[int] = None,
                 disable_subagents: bool = False, max_context_bytes: int = 196608,
                 baseline_ttl_seconds: Optional[Dict[str, int]] = None) -> None:
        super().__init__()
        self._worker_name, self._keep_recent = worker_name, keep_recent
        self._tool_msg_threshold = tool_msg_threshold
        self._enable_nudge, self._max_rounds = enable_nudge, max_rounds
        self._disable_subagents = disable_subagents
        self._max_context_bytes = max_context_bytes
        self._governor = BaseGovernorActivity(
            motive=OperationalMotive.SUSTAIN_DYNAMIC_BALANCE, ttl_by_risk=baseline_ttl_seconds,
        )

    def _effective_base_bytes(self) -> int:
        dynamic_bytes = CONTEXT_BYTES_BUDGET_VAR.get()
        return int(self._max_context_bytes if dynamic_bytes is None else dynamic_bytes)

    def _phase_limit_bytes(self, current_round: int, max_rounds: Optional[int]) -> int:
        """按轮次相位动态调整控熵字节阈值（探索期放宽、收口期收紧）"""
        base_bytes = self._effective_base_bytes()
        if not max_rounds or max_rounds <= 0:
            return base_bytes
        ratio = float(current_round) / float(max_rounds)
        if ratio < EXPLORATION_PHASE_RATIO:
            return int(base_bytes * EXPLORATION_LIMIT_FACTOR)
        factor = 1.0 if ratio < CONSOLIDATION_PHASE_RATIO else CONSOLIDATION_LIMIT_FACTOR
        return int(base_bytes * factor)

    @staticmethod
    def _strip_stale_baselines(messages: Sequence[BaseMessage]) -> List[BaseMessage]:
        """清除历史轮次遗留的基线快照，防止每轮重复堆积"""
        return [msg for msg in messages
                if not (isinstance(msg, HumanMessage) and str(getattr(msg, "content", "") or "")
                        .startswith(BASELINE_SNAPSHOT_PREFIX))]

    def _render_baseline_message(self, event: ReducedEventSnapshot, *, current_round: int,
                                 collapsed_count: int) -> HumanMessage:
        payload = {"round": current_round, "collapsed_messages": collapsed_count,
                   "claimed_written_files": list(event.claimed_written_files),
                   "read_files": list(event.imprint_legacy.get("read_files", [])),
                   "recent_notes": list(event.imprint_legacy.get("recent_notes", [])),
                   "latched_at": round(event.terminal_node_culmination, 2),
                   "risk_profile": event.risk_profile_name}
        return HumanMessage(content=(
            f"{BASELINE_SNAPSHOT_PREFIX} 第 {current_round} 轮中间历史已降维坍缩为事件快照，"
            f"以下为已核验的结构化印记（禁止重复读取已列明文件）："
            f"{json.dumps(payload, ensure_ascii=False)}"
        ))

    @staticmethod
    def _record_context_stats(total_bytes: int, folded: int) -> None:
        """累加控熵遥测：峰值取历史最大装配体积，折叠数按次累加（未注入时静默跳过）"""
        stats = CONTEXT_STATS_VAR.get()
        if stats is None:
            return
        stats[0] = max(stats[0], total_bytes)
        stats[1] += folded

    @dimension_stripping_phase(wrap_snapshot=False)
    def _culminate_context(self, process: CognitiveProcessSnapshot,
                           imprint: Dict[str, Any]) -> ReducedEventSnapshot:
        """上下文剪切过程经控制论降维切面坍缩：契约校验与代价记账统一由切面承担"""
        return self._governor.strip_dimension(process=process, trigger=CulminationTrigger.TARGET_ACHIEVED,
                                              resultant_state="compacted", imprint_override=dict(imprint),
                                              spatial_span=[self._worker_name])

    def _govern_context(self, messages: Sequence[BaseMessage], *, current_round: int,
                        max_rounds: Optional[int]) -> List[BaseMessage]:
        """Pre-call 控熵：基础折叠 -> 去重旧快照 -> 体积核算 -> 超阈值时剪切为事件快照"""
        cleaned = compact_tool_messages(messages, keep_recent=self._keep_recent,
                                        tool_msg_threshold=self._tool_msg_threshold)
        cleaned = self._strip_stale_baselines(cleaned)
        total_bytes = sum(estimate_message_bytes(msg) for msg in cleaned)
        limit_bytes = self._phase_limit_bytes(current_round, max_rounds)
        if total_bytes <= limit_bytes:
            self._record_context_stats(total_bytes, 0)
            return cleaned
        head, middle, tail = partition_messages_safely(cleaned, self._keep_recent)
        if not middle:
            self._record_context_stats(total_bytes, 0)
            return cleaned
        imprint = extract_imprint_from_messages(middle)
        previous_event = LAST_EVENT_VAR.get()
        merged_written = list(imprint.get("claimed_written_files") or [])
        if previous_event is not None:
            merged_written = list(dict.fromkeys(
                [*previous_event.claimed_written_files, *merged_written]))
        imprint["claimed_written_files"] = merged_written
        process = CognitiveProcessSnapshot(worker_name=self._worker_name, summary_payload=dict(imprint),
                                           control_risk_profile=ControlRiskProfile.PARAMETRIC_DYNAMIC)
        event = self._culminate_context(process, imprint)
        LAST_EVENT_VAR.set(event)
        logger.info("[DeepAgentContextWindow:%s] 控熵剪切触发 round=%s/%s | bytes=%d > limit=%d | 折叠消息=%d",
                    self._worker_name, current_round, max_rounds, total_bytes, limit_bytes, len(middle))
        self._record_context_stats(total_bytes, len(middle))
        return [*head, self._render_baseline_message(
            event, current_round=current_round, collapsed_count=len(middle)), *tail]

    @staticmethod
    def _extract_last_ai_message(response: ModelResponse) -> Optional[AIMessage]:
        for attr in ("messages", "result"):
            seq = getattr(response, attr, None)
            if isinstance(seq, Sequence) and seq and isinstance(seq[-1], AIMessage):
                return seq[-1]
        return response if isinstance(response, AIMessage) else None

    async def awrap_model_call(self, request: ModelRequest,
                               handler: Callable[[ModelRequest], Awaitable[ModelResponse]]
                               ) -> ModelResponse:
        raw_msgs = getattr(request, "messages", None) or []
        ai_count = sum(1 for m in raw_msgs if isinstance(m, AIMessage))
        raw_tools = list(getattr(request, "tools", None) or [])
        filtered_tools = ([t for t in raw_tools if getattr(t, "name", None) != "task"]
                          if self._disable_subagents else raw_tools)
        max_rounds = ROUND_BUDGET_VAR.get()
        max_rounds = self._max_rounds if max_rounds is None else max_rounds
        box = ROUND_BOX_VAR.get()
        if box is not None:
            box[0] += 1
        current_round = max(box[0] if box is not None else 0, ai_count + 1)
        compacted_msgs = self._govern_context(raw_msgs, current_round=current_round,
                                              max_rounds=max_rounds)
        # 1. 最后一轮（round >= max_rounds）硬熔断：物理剥离 tools=[]，提取遗言后抛出接力熔断信号
        if max_rounds is not None and current_round >= max_rounds:
            logger.warning("[DeepAgentContextWindow:%s] 触发最后一轮硬熔断 (round=%d/%d)，"
                           "剥离工具提取进度并触发接力熔断...",
                           self._worker_name, current_round, max_rounds)
            hard_stop = HumanMessage(content=build_hard_stop_prompt(current_round, max_rounds))
            stop_resp = await handler(request.override(messages=[*compacted_msgs, hard_stop], tools=[]))
            handover_text = str(getattr(self._extract_last_ai_message(stop_resp), "content", "") or "").strip()
            imprint_legacy: Dict[str, Any] = {
                "forced_handover_summary": handover_text or "到达轮次上限强制交接，请结合已有记忆与磁盘文件继续推进剩余任务。",
                "verified_files": list(getattr(LAST_EVENT_VAR.get(), "claimed_written_files", ()) or ())}
            raise ProcessCulminationRelaySignal(
                branch_name=self._worker_name, trigger="TEMPORAL_TIMEOUT", culminated_at=time.time(),
                imprint_legacy=imprint_legacy, risk_profile="PARAMETRIC_DYNAMIC")
        # 2. 倒数第 2 轮（round == max_rounds - 1）：注入收口指令
        if max_rounds is not None and max_rounds >= 2 and current_round == max_rounds - 1:
            logger.warning("[DeepAgentContextWindow:%s] 触发倒数第二轮收口提醒 (round=%d/%d)...",
                           self._worker_name, current_round, max_rounds)
            offload_nudge = HumanMessage(content=build_offload_nudge_prompt(current_round, max_rounds))
            effective_request = request.override(messages=[*compacted_msgs, offload_nudge],
                                                 tools=filtered_tools)
        else:
            changed = compacted_msgs != list(raw_msgs) or len(filtered_tools) != len(raw_tools)
            effective_request = (request.override(messages=compacted_msgs, tools=filtered_tools)
                                 if changed else request)
        resp = await handler(effective_request)
        if not self._enable_nudge:
            return resp
        last_ai = self._extract_last_ai_message(resp)
        if last_ai is None or getattr(last_ai, "tool_calls", None):
            return resp
        finish_reason = str((getattr(last_ai, "response_metadata", None) or {}).get("finish_reason", ""))
        if finish_reason.lower() == "length":
            current_msgs = list(getattr(effective_request, "messages", None) or [])
            nudge = HumanMessage(content=TRUNCATION_NUDGE_PROMPT)
            return await handler(effective_request.override(messages=[*current_msgs, last_ai, nudge]))
        return resp
