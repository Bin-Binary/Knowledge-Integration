# components/planning/dispatcher.py
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from components.planning.step_payload import StepPayloadManager
from components.planning.telemetry import (
    emit_plan_created,
    emit_planning_started,
    emit_replanning_started,
    emit_step_progress,
)
from infra.budget import BudgetResolution, BudgetResolver
from infra.event_bus import AsyncEventBus
from infra.exceptions import ProcessCulminationRelaySignal
from protocols import (
    AgentResolverProtocol,
    BudgetAwarePlannerProtocol,
    BudgetAwareWorkerProtocol,
    PlannerProtocol,
    RuntimeMemoryProtocol,
)
from schemas import AgentResponse, AgentStatus, AgentStep, RouteContext, RouteDecision
from schemas.plan import ExecutionPlan, PlanStep, StepExecutionRecord
from schemas.planning_events import BudgetUsageTrace, TaskVerifiedSuccessEvent

logger = logging.getLogger(__name__)


class DagTaskDispatcher:
    """DAG 并发调度中枢（确定性拓扑派发、异常驱动单步滚动接力、增量状态封存、局部重规划）"""

    def __init__(
        self,
        *,
        planner: PlannerProtocol,
        resolver: AgentResolverProtocol,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        event_bus: Optional[AsyncEventBus] = None,
        max_concurrency: int = 4,
        max_replans: int = 3,
        max_step_relays: int = 8,
        budget_resolver: Optional[BudgetResolver] = None,
    ) -> None:
        self._planner = planner
        self._resolver = resolver
        self._memory = runtime_memory
        self._payload = StepPayloadManager(runtime_memory)
        self._bus = event_bus
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._max_replans = max(0, max_replans)
        self._max_step_relays = max(0, max_step_relays)
        self._budget = budget_resolver
        self._relay_events = 0
        self._active_budget: Optional[BudgetResolution] = None

    def _resolve_worker_id(self, requested_id: str, active_ids: List[str]) -> str:
        if requested_id in active_ids:
            return requested_id
        for fallback in ("local_sandbox_agent", "general_chat_agent"):
            if fallback in active_ids:
                return fallback
        return active_ids[0]

    async def _run_worker_with_crash_relay(
        self,
        worker: Any,
        current_ctx: RouteContext,
        step_dec: RouteDecision,
        worker_id: str,
    ) -> AgentResponse:
        """
        执行 worker 并将崩溃/失败统一转为接力熔断信号，
        确保 culminate_process 路径在任何异常情况下均能触发。
        """
        try:
            resp = await worker.run(current_ctx, step_dec)
            if resp.status == AgentStatus.FAILED:
                raise ProcessCulminationRelaySignal(
                    branch_name=worker_id,
                    trigger="ENTROPIC_FRICTION",
                    culminated_at=time.time(),
                    imprint_legacy={
                        "forced_handover_summary": resp.error_message or "执行异常崩溃",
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

    async def _run_dag_batch(
        self,
        plan: ExecutionPlan,
        status_map: Dict[int, str],
        base_context: RouteContext,
        base_decision: RouteDecision,
        active_ids: List[str],
        prior_completed: Optional[Dict[int, StepExecutionRecord]] = None,
    ) -> tuple[Dict[int, StepExecutionRecord], Optional[str], List[str]]:
        # 继承前置批次已成功的步骤，实现重规划断点续传
        completed: Dict[int, StepExecutionRecord] = dict(prior_completed or {})
        golden_refs: List[str] = []
        pending: Dict[int, PlanStep] = {
            s.step_id: s for s in plan.steps if s.step_id not in completed
        }
        error_reason: Optional[str] = None

        # 同步标记继承步骤的遥测状态
        for sid in completed:
            if sid in status_map:
                status_map[sid] = "completed"

        async def _execute_step(step: PlanStep) -> None:
            nonlocal error_reason
            if error_reason is not None:
                return

            worker_id = self._resolve_worker_id(step.assigned_node, active_ids)
            worker = self._resolver.get(worker_id)
            self._apply_worker_budget(worker)
            base_step_ctx = self._payload.build_step_context(base_context, plan, step, completed)
            step_dec = base_decision.model_copy(update={"target_node": worker_id})

            async with self._semaphore:
                if error_reason is not None:
                    return
                status_map[step.step_id] = "running"
                emit_step_progress(
                    plan,
                    status_map,
                    step,
                    phase="plan_step_running",
                    message=f"🔄 **[Step #{step.step_id}]** 派发至 `{worker_id}` 执行中...\n",
                )

                relay_count = 0
                current_ctx = base_step_ctx
                relay_history: List[str] = []

                try:
                    while True:
                        try:
                            resp = await self._run_worker_with_crash_relay(
                                worker, current_ctx, step_dec, worker_id
                            )
                            final_text = resp.final_answer or ""
                            if relay_history:
                                final_text = (
                                    f"【经过 {relay_count} 次滚动接力最终收敛】\n"
                                    + "\n".join(relay_history)
                                    + f"\n\n【最终棒次产出】\n{final_text}"
                                )
                            break

                        except ProcessCulminationRelaySignal as relay_sig:
                            if relay_count >= self._max_step_relays:
                                raise RuntimeError(
                                    f"Step #{step.step_id} 超出最大单步滚动接力上限 ({self._max_step_relays} 次): "
                                    f"last_trigger={relay_sig.trigger}"
                                ) from relay_sig

                            relay_count += 1
                            self._relay_events += 1
                            imprint_json = json.dumps(relay_sig.imprint_legacy, ensure_ascii=False, indent=2)
                            relay_history.append(
                                f"- 第 {relay_count} 棒止损印记 ({relay_sig.branch_name}): {imprint_json}"
                            )

                            logger.info(
                                "[DagDispatcher] 捕获接力熔断信号 Step #%d (%d/%d) | branch=%s | trigger=%s",
                                step.step_id,
                                relay_count,
                                self._max_step_relays,
                                relay_sig.branch_name,
                                relay_sig.trigger,
                            )
                            emit_step_progress(
                                plan,
                                status_map,
                                step,
                                phase="plan_step_running",
                                message=(
                                    f"🔁 **[Step #{step.step_id}]** 触发主动止损熔断，开启第 {relay_count} 棒干净上下文接力...\n"
                                ),
                            )

                            # 构造纯净接力上下文：剥离前序膨胀历史，仅注入固化印记继续推进
                            imprint = relay_sig.imprint_legacy or {}
                            verified_files = imprint.get("verified_files") or []
                            already_read_section = (
                                "以下文件已在前置棒次中读取分析，**严禁重复读取**，"
                                "请直接引用印记中的结论：\n"
                                + "\n".join(f"  - {f}" for f in verified_files)
                                if verified_files
                                else "请从前置印记中提取已读取的文件清单，"
                                "**严禁重复读取已分析过的文件**，直接引用印记中的结论继续推进。"
                            )
                            relay_input = (
                                f"{base_step_ctx.current_input}\n\n"
                                f"【单步滚动接力通知 (第 {relay_count}/{self._max_step_relays} 棒)】\n"
                                f"前置执行分支 `{relay_sig.branch_name}` 因 `{relay_sig.trigger}` 已主动阶段性交卷，"
                                f"以下为已验证固化的阶段印记（包含已完成成果与待办清单）：\n"
                                f"```json\n{imprint_json}\n```\n"
                                f"**强制指令：**\n"
                                f"1. 请先调用 `cybernetics__reinject_baseline` 校验上述印记时效，仅基于有效基线继续推进；\n"
                                f"2. {already_read_section}\n"
                                f"3. 请直接基于上述基准继续完成剩余未竟工作。"
                            )
                            current_ctx = base_step_ctx.model_copy(
                                update={
                                    "session_id": f"{base_context.session_id}:v{plan.plan_version}_s{step.step_id}_r{relay_count}_{uuid.uuid4().hex[:4]}",
                                    "current_input": relay_input,
                                }
                            )

                    sealed = await self._payload.offload_and_seal(
                        base_context.session_id, step, worker_id, final_text
                    )
                    # 新增：单步完成即刻落盘检查点，支持中断/重启后断点续作
                    await self._payload.save_checkpoint(base_context.session_id, sealed)

                    completed[step.step_id] = sealed
                    golden_refs.extend(sealed.output_memory_refs)
                    pending.pop(step.step_id, None)

                    status_map[step.step_id] = "completed"
                    emit_step_progress(
                        plan,
                        status_map,
                        step,
                        phase="plan_step_completed",
                        message=f"✅ **[Step #{step.step_id}]** 完成: {sealed.brief_summary}\n",
                    )
                except Exception as exc:
                    if type(exc).__name__ == "GraphInterrupt":
                        raise
                    error_reason = f"Step #{step.step_id} ({worker_id}) 失败: {exc}"
                    status_map[step.step_id] = "failed"
                    emit_step_progress(
                        plan,
                        status_map,
                        step,
                        phase="plan_step_failed",
                        message=f"❌ **[Step #{step.step_id}]** 异常: {str(exc)[:120]}\n",
                    )

        while pending and error_reason is None:
            ready = [s for s in pending.values() if all(d in completed for d in s.depends_on)]
            if not ready:
                error_reason = "DAG 存在未满足依赖或死锁"
                break
            await asyncio.gather(*(_execute_step(s) for s in ready))

        return completed, error_reason, golden_refs

    @staticmethod
    def _synthesize_answer(goal: str, steps: List[AgentStep]) -> str:
        if len(steps) == 1:
            return steps[0].observation
        body = "\n".join(f"- **{s.thought}** (`{s.action}`): {s.observation}" for s in steps)
        return f"已完成目标「{goal}」的全部子任务：\n\n{body}"

    def _intent_of(self, decision: RouteDecision) -> str:
        """粗键信号唯一来源（D12 相位 1）：RouteDecision.params['intent']"""
        return str(decision.params.get("intent", "") or "")

    def _apply_phase_one_budget(self, intent: str) -> Optional[BudgetResolution]:
        """相位 1：plan 尚不存在，只解析粗键，用于收紧 planner 探测轮次并告知并发容量（D14）"""
        if self._budget is None:
            return None
        resolution = self._budget.resolve_for_intent(intent)
        planner = self._planner
        if isinstance(planner, BudgetAwarePlannerProtocol):
            planner.apply_budget(
                max_rounds=resolution.max_rounds,
                max_concurrency=resolution.max_concurrency,
            )
        return resolution

    def _apply_worker_budget(self, worker: Any) -> None:
        """D14 相位 2：把本轮解析出的轮次预算注入支持该协议的执行器（不支持的静默跳过）"""
        if self._active_budget is None or not isinstance(worker, BudgetAwareWorkerProtocol):
            return
        try:
            worker.apply_budget(max_rounds=self._active_budget.max_rounds)
        except Exception as exc:
            logger.warning(
                "[DagDispatcher] 执行器 %s 注入轮次预算失败（保持静态档位）: %s",
                getattr(worker, "agent_id", "unknown"),
                exc,
            )
    def _budget_trace(
        self, resolution: Optional[BudgetResolution], replan_count: int
    ) -> Optional[BudgetUsageTrace]:
        """打包本次任务的预算快照与实际消耗（D5 反思输入：纯数值，可离线确定性聚合）"""
        if resolution is None:
            return None
        return BudgetUsageTrace(
            task_type=resolution.task_type,
            intent=resolution.intent,
            complexity=resolution.effective_complexity,
            max_rounds=resolution.max_rounds,
            max_step_relays=resolution.max_step_relays,
            max_replans=resolution.max_replans,
            max_concurrency=resolution.max_concurrency,
            replans_used=replan_count,
            relays_used=self._relay_events,
            source=resolution.source,
            card_id=resolution.card_id,
            policy_version=resolution.policy_version,
        )
    def _apply_phase_two_budget(
        self, intent: str, plan: ExecutionPlan
    ) -> Optional[BudgetResolution]:
        """相位 2：细键 + 结构派生复杂度，并发/接力/重规划按解析结果即时生效（D14 / D16）"""
        if self._budget is None:
            return None
        resolution = self._budget.resolve_for_plan(intent=intent, plan=plan)
        self._active_budget = resolution
        self._semaphore = asyncio.Semaphore(max(1, resolution.max_concurrency))
        self._max_replans = max(0, resolution.max_replans)
        self._max_step_relays = max(0, resolution.max_step_relays)
        return resolution

    async def execute(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        active_ids = [aid for aid in self._resolver.list_active_ids() if aid != "plan_solve_agent"]
        if not active_ids:
            return AgentResponse(status=AgentStatus.FAILED, final_answer="", error_message="运行时无可用执行器")

        intent = self._intent_of(decision)
        self._relay_events = 0
        self._apply_phase_one_budget(intent)

        emit_planning_started()
        plan: ExecutionPlan = await self._planner.create_plan(context)
        resolution = self._apply_phase_two_budget(intent, plan)
        status_map = {s.step_id: "pending" for s in plan.steps}
        await emit_plan_created(
            plan,
            status_map,
            session_id=context.session_id,
            runtime_memory=self._memory,
        )

        # 替换原来的空字典初始化：冷启动自动捞取该 session_id 历史上已落盘的检查点
        persisted_completed: Dict[int, StepExecutionRecord] = await self._payload.load_checkpoints(
            context.session_id, [s.step_id for s in plan.steps]
        )
        if persisted_completed:
            logger.info(
                "[DagDispatcher] 会话 %s 恢复 %d 个历史检查点，将自动跳过已完成步骤: %s",
                context.session_id,
                len(persisted_completed),
                sorted(persisted_completed.keys()),
            )
        all_steps: List[AgentStep] = [
            AgentStep(
                step_index=idx + 1,
                thought=f"Step #{sid} (检查点恢复)",
                action=rec.assigned_node,
                observation=rec.inline_output or rec.brief_summary,
            )
            for idx, (sid, rec) in enumerate(sorted(persisted_completed.items()))
        ]
        golden_refs: List[str] = [
            ref for rec in persisted_completed.values() for ref in rec.output_memory_refs
        ]
        replan_count = 0

        while True:
            if not plan.steps:
                return AgentResponse(
                    status=AgentStatus.COMPLETED,
                    final_answer=self._synthesize_answer(context.current_input, all_steps),
                    steps=all_steps,
                )

            completed, err_reason, batch_refs = await self._run_dag_batch(
                plan,
                status_map,
                context,
                decision,
                active_ids,
                prior_completed=persisted_completed,
            )
            golden_refs.extend(batch_refs)

            # 仅将本批次新增完成的步骤追加到轨迹中
            for sid in sorted(completed.keys()):
                if sid not in persisted_completed:
                    rec = completed[sid]
                    persisted_completed[sid] = rec
                    all_steps.append(
                        AgentStep(
                            step_index=len(all_steps) + 1,
                            thought=f"Step #{sid}",
                            action=rec.assigned_node,
                            observation=rec.inline_output or rec.brief_summary,
                        )
                    )

            if err_reason is None:
                if golden_refs and self._bus is not None:
                    await self._bus.publish(
                        TaskVerifiedSuccessEvent(
                            session_id=context.session_id,
                            plan_version=plan.plan_version,
                            task_summary=context.current_input[:160],
                            golden_info_ids=list(dict.fromkeys(golden_refs)),
                            budget_usage=self._budget_trace(resolution, replan_count),
                        )
                    )
                return AgentResponse(
                    status=AgentStatus.COMPLETED,
                    final_answer=self._synthesize_answer(context.current_input, all_steps),
                    steps=all_steps,
                    metadata={"plan_version": plan.plan_version, "golden_refs": golden_refs},
                )

            if replan_count >= self._max_replans:
                return AgentResponse(
                    status=AgentStatus.FAILED,
                    final_answer="",
                    error_message=f"超出最大重规划上限 ({self._max_replans} 次): {err_reason}",
                    steps=all_steps,
                )

            replan_count += 1
            emit_replanning_started(plan.plan_version + 1)
            plan = await self._planner.replan(context, plan, all_steps, err_reason)
            resolution = self._apply_phase_two_budget(intent, plan)
            status_map = {s.step_id: "pending" for s in plan.steps}
            await emit_plan_created(
                plan,
                status_map,
                session_id=context.session_id,
                runtime_memory=self._memory,
            )
