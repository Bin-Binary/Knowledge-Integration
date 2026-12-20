# components/planning/step_runner.py
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

from components.planning.relay_handler import StepRelayGovernor
from components.planning.step_payload import StepPayloadManager
from components.planning.telemetry import emit_step_progress
from infra.exceptions import ProcessCulminationRelaySignal
from protocols import AgentResolverProtocol, BudgetAwareWorkerProtocol
from schemas import AgentResponse, AgentStatus, RouteContext, RouteDecision
from schemas.plan import ExecutionPlan, PlanStep, StepExecutionRecord

logger = logging.getLogger(__name__)
_WORKER_FALLBACKS = ("local_sandbox_agent", "general_chat_agent")


class DagStepRunner:
    """单步执行器：封装 Worker 调用、崩溃转接力熔断、滚动重试与产物封存（不含宏观编排职责）"""
    def __init__(
        self,
        *,
        resolver: AgentResolverProtocol,
        payload_manager: StepPayloadManager,
        relay_governor: StepRelayGovernor,
        max_worker_rounds: Optional[int] = None,
    ) -> None:
        self._resolver = resolver
        self._payload = payload_manager
        self._relay_governor = relay_governor
        self._max_worker_rounds = max_worker_rounds
        self.relay_events: int = 0
        self.max_step_relay_per_step: int = 0
    def reset_counters(self) -> None:
        """任务开始时清零接力计数器：relay_events 为会话累计，max_step_relay_per_step 为单步峰值"""
        self.relay_events = 0
        self.max_step_relay_per_step = 0
    def update_runtime(
        self, *, relay_governor: StepRelayGovernor, max_worker_rounds: Optional[int]
    ) -> None:
        """相位 2 动态预算热更新：替换接力治理者并刷新单 worker 轮次上限"""
        self._relay_governor = relay_governor
        self._max_worker_rounds = max_worker_rounds
    @staticmethod
    def resolve_worker_id(requested_id: str, active_ids: List[str]) -> str:
        """执行器 ID 兜底解析：本地沙箱 -> 通用对话 -> 首个可用"""
        if requested_id in active_ids:
            return requested_id
        for fallback in _WORKER_FALLBACKS:
            if fallback in active_ids:
                return fallback
        return active_ids[0]
    def apply_worker_budget(self, worker: Any) -> None:
        """D14 相位 2：把本轮解析出的轮次预算注入支持该协议的执行器（不支持的静默跳过）"""
        if self._max_worker_rounds is None or not isinstance(worker, BudgetAwareWorkerProtocol):
            return
        try:
            worker.apply_budget(max_rounds=self._max_worker_rounds)
        except Exception as exc:
            logger.warning(
                "[DagStepRunner] 执行器 %s 注入轮次预算失败（保持静态档位）: %s",
                getattr(worker, "agent_id", "unknown"),
                exc,
            )
    @staticmethod
    async def _run_with_crash_relay(
        worker: Any, current_ctx: RouteContext, step_dec: RouteDecision, worker_id: str
    ) -> AgentResponse:
        """执行 worker 并将崩溃/失败统一转为接力熔断信号，确保 culminate_process 路径永不丢失"""
        try:
            resp = await worker.run(current_ctx, step_dec)
            if resp.status == AgentStatus.FAILED:
                raise ProcessCulminationRelaySignal(
                    branch_name=worker_id,
                    trigger="ENTROPIC_FRICTION",
                    culminated_at=time.time(),
                    imprint_legacy={
                        "forced_handover_summary": resp.error_message or "执行异常崩溃"
                    },
                    risk_profile="PARAMETRIC_DYNAMIC",
                )
            return resp
        except ProcessCulminationRelaySignal:
            raise
        except Exception as exc:
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt"):
                raise
            raise ProcessCulminationRelaySignal(
                branch_name=worker_id,
                trigger="ENTROPIC_FRICTION",
                culminated_at=time.time(),
                imprint_legacy={"forced_handover_summary": str(exc)},
                risk_profile="PARAMETRIC_DYNAMIC",
            ) from exc
    async def _run_until_converged(
        self,
        *,
        plan: ExecutionPlan,
        step: PlanStep,
        status_map: Dict[int, str],
        base_step_ctx: RouteContext,
        base_session_id: str,
        worker: Any,
        worker_id: str,
        step_dec: RouteDecision,
        abort_event: asyncio.Event,
    ) -> str:
        """滚动接力循环：捕获接力熔断信号后换干净上下文继续，直至某一棒正常收敛"""
        relay_count = 0
        current_ctx = base_step_ctx
        relay_history: List[str] = []
        while True:
            if abort_event.is_set():
                logger.info("[DagStepRunner] 收到批次中止信号，终止 Step #%d 后续接力 (已跑 %d 棒)",
                            step.step_id, relay_count)
                raise asyncio.CancelledError(f"Step #{step.step_id} 因批次 abort 信号提前终止")
            try:
                resp = await self._run_with_crash_relay(worker, current_ctx, step_dec, worker_id)
                final_text = resp.final_answer or ""
                if relay_history:
                    final_text = (
                        f"【经过 {relay_count} 次滚动接力最终收敛】\n"
                        + "\n".join(relay_history)
                        + f"\n\n【最终棒次产出】\n{final_text}"
                    )
                return final_text
            except ProcessCulminationRelaySignal as relay_sig:
                relay_count += 1
                self.max_step_relay_per_step = max(self.max_step_relay_per_step, relay_count)
                if abort_event.is_set():
                    logger.info("[DagStepRunner] 收到批次中止信号，终止 Step #%d 后续接力 (已跑 %d 棒)",
                                step.step_id, relay_count)
                    raise asyncio.CancelledError(f"Step #{step.step_id} 因批次 abort 信号提前终止")
                current_ctx = self._relay_governor.prepare_next_relay(
                    base_step_ctx=base_step_ctx,
                    base_session_id=base_session_id,
                    plan_version=plan.plan_version,
                    step_id=step.step_id,
                    relay_count=relay_count,
                    relay_sig=relay_sig,
                    relay_history=relay_history,
                )
                self.relay_events += 1
                logger.info(
                    "[DagStepRunner] 捕获接力熔断信号 Step #%d (%d/%d) | branch=%s | trigger=%s",
                    step.step_id, relay_count, self._relay_governor.max_step_relays,
                    relay_sig.branch_name, relay_sig.trigger,
                )
                emit_step_progress(
                    plan, status_map, step, phase="plan_step_running",
                    message=f"🔁 **[Step #{step.step_id}]** 触发主动止损熔断，"
                    f"开启第 {relay_count} 棒干净上下文接力...\n",
                )
    async def execute_step(
        self,
        *,
        plan: ExecutionPlan,
        step: PlanStep,
        status_map: Dict[int, str],
        base_context: RouteContext,
        base_decision: RouteDecision,
        active_ids: List[str],
        completed: Dict[int, StepExecutionRecord],
        semaphore: asyncio.Semaphore,
        abort_event: asyncio.Event,
    ) -> StepExecutionRecord:
        """在并发槽位内执行单步：抢占中止事件 -> 滚动接力 -> 封存产物 -> 落盘检查点"""
        if abort_event.is_set():
            raise asyncio.CancelledError()
        worker_id = self.resolve_worker_id(step.assigned_node, active_ids)
        worker = self._resolver.get(worker_id)
        self.apply_worker_budget(worker)
        base_step_ctx = self._payload.build_step_context(base_context, plan, step, completed)
        step_dec = base_decision.model_copy(update={"target_node": worker_id})
        async with semaphore:
            if abort_event.is_set():
                raise asyncio.CancelledError()
            status_map[step.step_id] = "running"
            emit_step_progress(
                plan, status_map, step, phase="plan_step_running",
                message=f"🔄 **[Step #{step.step_id}]** 派发至 `{worker_id}` 执行中...\n",
            )
            try:
                final_text = await self._run_until_converged(
                    plan=plan, step=step, status_map=status_map,
                    base_step_ctx=base_step_ctx, base_session_id=base_context.session_id,
                    worker=worker, worker_id=worker_id, step_dec=step_dec,
                    abort_event=abort_event,
                )
                sealed = await self._payload.offload_and_seal(
                    base_context.session_id, step, worker_id, final_text
                )
                # 单步完成即刻落盘检查点，支持中断/重启后断点续作
                await self._payload.save_checkpoint(base_context.session_id, sealed)
            except Exception as exc:
                if type(exc).__name__ == "GraphInterrupt":
                    raise
                status_map[step.step_id] = "failed"
                emit_step_progress(
                    plan, status_map, step, phase="plan_step_failed",
                    message=f"❌ **[Step #{step.step_id}]** 异常: {str(exc)[:120]}\n",
                )
                raise
            status_map[step.step_id] = "completed"
            emit_step_progress(
                plan, status_map, step, phase="plan_step_completed",
                message=f"✅ **[Step #{step.step_id}]** 完成: {sealed.brief_summary}\n",
            )
            return sealed