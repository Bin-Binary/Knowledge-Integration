# components/planning/dispatcher.py
from __future__ import annotations

import asyncio
import logging
from typing import Dict, List, Optional

from components.planning.step_payload import StepPayloadManager
from components.planning.telemetry import (
    emit_plan_created,
    emit_planning_started,
    emit_replanning_started,
    emit_step_progress,
)
from infra.cybernetics import BaseGovernorActivity, CulminationTrigger, OperationalMotive
from infra.event_bus import AsyncEventBus
from protocols import AgentResolverProtocol, PlannerProtocol, RuntimeMemoryProtocol
from schemas import AgentResponse, AgentStatus, AgentStep, RouteContext, RouteDecision
from schemas.plan import ExecutionPlan, PlanStep, StepExecutionRecord
from schemas.planning_events import TaskVerifiedSuccessEvent

logger = logging.getLogger(__name__)


class DagTaskDispatcher(BaseGovernorActivity):
    """控制论宏观调控与 DAG 并发调度中枢（零 LLM 路由、确定性拓扑派发、塑性重规划闭环）"""

    def __init__(
        self,
        *,
        planner: PlannerProtocol,
        resolver: AgentResolverProtocol,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        event_bus: Optional[AsyncEventBus] = None,
        max_concurrency: int = 4,
        max_replans: int = 3,
    ) -> None:
        super().__init__(motive=OperationalMotive.REALIZE_AN_INTENTION)
        self._planner = planner
        self._resolver = resolver
        self._memory = runtime_memory
        self._payload = StepPayloadManager(runtime_memory)
        self._bus = event_bus
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._max_replans = max(0, max_replans)

    def _resolve_worker_id(self, requested_id: str, active_ids: List[str]) -> str:
        if requested_id in active_ids:
            return requested_id
        for fallback in ("local_sandbox_agent", "general_chat_agent"):
            if fallback in active_ids:
                return fallback
        return active_ids[0]

    async def _run_dag_batch(
        self,
        plan: ExecutionPlan,
        status_map: Dict[int, str],
        base_context: RouteContext,
        base_decision: RouteDecision,
        active_ids: List[str],
    ) -> tuple[Dict[int, StepExecutionRecord], Optional[str], List[str]]:
        completed: Dict[int, StepExecutionRecord] = {}
        golden_refs: List[str] = []
        pending: Dict[int, PlanStep] = {s.step_id: s for s in plan.steps}
        error_reason: Optional[str] = None

        async def _execute_step(step: PlanStep) -> None:
            nonlocal error_reason
            if error_reason is not None:
                return

            worker_id = self._resolve_worker_id(step.assigned_node, active_ids)
            worker = self._resolver.get(worker_id)
            step_ctx = self._payload.build_step_context(base_context, plan, step, completed)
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
                try:
                    resp = await worker.run(step_ctx, step_dec)
                    if resp.status == AgentStatus.FAILED:
                        raise RuntimeError(resp.error_message or f"Step #{step.step_id} 执行失败")

                    sealed = await self._payload.offload_and_seal(
                        base_context.session_id, step, worker_id, resp.final_answer or ""
                    )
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

    async def execute(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        active_ids = [aid for aid in self._resolver.list_active_ids() if aid != "plan_solve_agent"]
        if not active_ids:
            return AgentResponse(status=AgentStatus.FAILED, final_answer="", error_message="运行时无可用执行器")
        # 1. 首次规划生成后落盘
        emit_planning_started()
        plan: ExecutionPlan = await self._planner.create_plan(context)
        status_map = {s.step_id: "pending" for s in plan.steps}
        await emit_plan_created(
            plan,
            status_map,
            session_id=context.session_id,
            runtime_memory=self._memory,
        )

        all_steps: List[AgentStep] = []
        golden_refs: List[str] = []
        replan_count = 0

        while True:
            if not plan.steps:
                return AgentResponse(
                    status=AgentStatus.COMPLETED,
                    final_answer=self._synthesize_answer(context.current_input, all_steps),
                    steps=all_steps,
                )

            completed, err_reason, batch_refs = await self._run_dag_batch(
                plan, status_map, context, decision, active_ids
            )
            golden_refs.extend(batch_refs)

            for sid in sorted(completed.keys()):
                rec = completed[sid]
                all_steps.append(
                    AgentStep(
                        step_index=len(all_steps) + 1,
                        thought=f"Step #{sid}",
                        action=rec.assigned_node,
                        observation=rec.inline_output or rec.brief_summary,
                    )
                )

            if err_reason is None:
                self.strip_dimension(
                    plan,
                    trigger=CulminationTrigger.TARGET_ACHIEVED,
                    spatial_span=["dag_dispatcher"],
                    imprint_legacy={"completed_count": len(all_steps)},
                )
                if golden_refs and self._bus is not None:
                    await self._bus.publish(
                        TaskVerifiedSuccessEvent(
                            session_id=context.session_id,
                            plan_version=plan.plan_version,
                            task_summary=context.current_input[:160],
                            golden_info_ids=list(dict.fromkeys(golden_refs)),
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

            # 2. 重规划生成后落盘
            replan_count += 1
            emit_replanning_started(plan.plan_version + 1)
            plan = await self._planner.replan(context, plan, all_steps, err_reason)
            status_map = {s.step_id: "pending" for s in plan.steps}
            await emit_plan_created(
                plan,
                status_map,
                session_id=context.session_id,
                runtime_memory=self._memory,
            )
