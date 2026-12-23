# components/planning/dispatcher.py
# 宏观编排中枢：拓扑派发 / 检查点恢复 / 重规划；单步执行已下沉至 step_runner.py
from __future__ import annotations
import asyncio
import logging
from typing import Dict, List, Optional
from components.planning.relay_handler import StepRelayGovernor
from components.planning.step_payload import StepPayloadManager
from components.planning.step_runner import DagStepRunner
from components.planning.telemetry import emit_plan_created, emit_planning_started, emit_replanning_started
from infra.budget import BudgetResolution, BudgetResolver
from infra.event_bus import AsyncEventBus
from infra.observability.token_usage import TokenUsageRecorder
from protocols import (
    AgentResolverProtocol, BudgetAwarePlannerProtocol, PlannerProtocol, RuntimeMemoryProtocol,
)
from schemas import AgentResponse, AgentStatus, AgentStep, RouteContext, RouteDecision
from schemas.plan import ExecutionPlan, PlanStep, StepExecutionRecord
from schemas.planning_events import BudgetUsageTrace, TaskVerifiedSuccessEvent

logger = logging.getLogger(__name__)

class DagTaskDispatcher:
    """DAG 并发调度中枢：确定性拓扑派发、增量状态封存、局部重规划（单步细节交给 DagStepRunner）"""
    def __init__(self, *, planner: PlannerProtocol, resolver: AgentResolverProtocol,
                 runtime_memory: Optional[RuntimeMemoryProtocol] = None,
                 event_bus: Optional[AsyncEventBus] = None, max_concurrency: int = 4,
                 max_replans: int = 3, max_step_relays: int = 3,
                 budget_resolver: Optional[BudgetResolver] = None) -> None:
        self._planner = planner
        self._resolver = resolver
        self._memory = runtime_memory
        self._payload = StepPayloadManager(runtime_memory)
        self._bus = event_bus
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._max_replans = max(0, max_replans)
        self._max_step_relays = max(0, max_step_relays)
        self._relay_governor = StepRelayGovernor(max_step_relays=self._max_step_relays)
        self._step_runner = DagStepRunner(resolver=resolver, payload_manager=self._payload,
                                          relay_governor=self._relay_governor)
        self._budget = budget_resolver
        self._active_budget: Optional[BudgetResolution] = None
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
        if isinstance(self._planner, BudgetAwarePlannerProtocol):
            self._planner.apply_budget(
                max_rounds=int(resolution.value("max_probe_rounds", resolution.max_rounds)),
                max_concurrency=resolution.max_concurrency,
                max_probe_obs_chars=int(resolution.allocations.get("max_probe_obs_chars", 0) or 0) or None,
                max_context_bytes=int(resolution.allocations.get("max_context_bytes", 0) or 0) or None,
            )
        return resolution
    def _apply_phase_two_budget(self, intent: str,
                                plan: ExecutionPlan) -> Optional[BudgetResolution]:
        """相位 2：细键 + 结构派生复杂度，并发/接力/重规划按解析结果即时生效（D14 / D16）"""
        if self._budget is None:
            return None
        resolution = self._budget.resolve_for_plan(intent=intent, plan=plan)
        self._active_budget = resolution
        self._semaphore = asyncio.Semaphore(max(1, resolution.max_concurrency))
        self._max_replans, self._max_step_relays = max(0, resolution.max_replans), max(0, resolution.max_step_relays)
        self._relay_governor = StepRelayGovernor(max_step_relays=self._max_step_relays)
        self._step_runner.update_runtime(relay_governor=self._relay_governor,
                                         max_worker_rounds=self._worker_rounds(resolution))
        return resolution
    def _worker_rounds(self, resolution: BudgetResolution) -> int:
        """18 项业务键优先：max_worker_rounds 缺省回退 legacy max_rounds 与静态复杂度表"""
        return int(resolution.value("max_worker_rounds", resolution.max_rounds))
    def _apply_worker_budget(self, worker) -> None:
        """向后兼容入口：相位 2 预算注入（单步执行内部已自动注入，此处仅保留旧调用路径）"""
        if self._active_budget is None:
            return
        self._step_runner.update_runtime(relay_governor=self._relay_governor,
                                         max_worker_rounds=self._worker_rounds(self._active_budget))
        self._step_runner.apply_worker_budget(worker)
    def _budget_trace(self, resolution: Optional[BudgetResolution],
                      replan_count: int) -> Optional[BudgetUsageTrace]:
        """打包本次任务的预算快照与实际消耗（D5 反思输入：纯数值，可离线确定性聚合）"""
        if resolution is None:
            return None
        usage = TokenUsageRecorder.shared().snapshot()
        return BudgetUsageTrace(
            task_type=resolution.task_type, intent=resolution.intent,
            complexity=resolution.effective_complexity, max_worker_rounds=self._worker_rounds(resolution),
            max_step_relays=resolution.max_step_relays, max_replans=resolution.max_replans,
            max_concurrency=resolution.max_concurrency, replans_used=replan_count,
            relays_used=self._step_runner.relay_events,
            observed_max_step_relays=self._step_runner.max_step_relay_per_step,
            source=resolution.source,
            card_id=resolution.card_id, policy_version=resolution.policy_version,
            **{k: usage[k] for k in ("prompt_tokens", "cached_tokens", "completion_tokens")})
    async def _run_dag_batch(self, plan: ExecutionPlan, status_map: Dict[int, str],
                             base_context: RouteContext, base_decision: RouteDecision,
                             active_ids: List[str], prior_completed: Optional[Dict[int, StepExecutionRecord]] = None,
                             ) -> tuple[Dict[int, StepExecutionRecord], Optional[str], List[str]]:
        # 继承前置批次已成功的步骤，实现重规划断点续传
        completed, golden_refs = dict(prior_completed or {}), []
        pending = {s.step_id: s for s in plan.steps if s.step_id not in completed}
        error_reason: Optional[str] = None
        abort_event = asyncio.Event()
        for sid in completed:
            status_map[sid] = "completed"
        async def _dispatch(step: PlanStep) -> None:
            nonlocal error_reason
            try:
                record = await self._step_runner.execute_step(
                    plan=plan, step=step, status_map=status_map, base_context=base_context,
                    base_decision=base_decision, active_ids=active_ids, completed=completed,
                    semaphore=self._semaphore, abort_event=abort_event,
                )
            except asyncio.CancelledError:
                return
            except Exception as exc:
                if type(exc).__name__ == "GraphInterrupt":
                    raise
                if error_reason is None:
                    error_reason = f"Step #{step.step_id} ({step.assigned_node}) 失败: {exc}"
                abort_event.set()
                return
            completed[step.step_id] = record
            golden_refs.extend(record.output_memory_refs)
            pending.pop(step.step_id, None)
        while pending and error_reason is None:
            ready = [s for s in pending.values() if all(d in completed for d in s.depends_on)]
            if not ready:
                error_reason = "DAG 存在未满足依赖或死锁"
                break
            await asyncio.gather(*(_dispatch(s) for s in ready))
        return completed, error_reason, golden_refs
        
    async def _restore_state(self, context: RouteContext,
                             plan: ExecutionPlan) -> tuple[Dict[int, StepExecutionRecord], List[AgentStep], List[str]]:
        # 如果是用户主动触发的重规划（is_replan=True），严禁恢复上一版计划的残留检查点
        if getattr(plan, "is_replan", False):
            logger.info("[DagDispatcher] 会话 %s 检测到重规划 (v%s, replan_count=%s)，跳过旧检查点恢复以强制重新执行",
                        context.session_id, plan.plan_version, getattr(plan, "replan_count", 0))
            return {}, [], []

        persisted = await self._payload.load_checkpoints(context.session_id,
                                                        [s.step_id for s in plan.steps])
        # 如果上一轮任务的所有步骤都已经是 completed（说明上一轮已正常完结，本次是同会话下的全新 /plan 请求），也不应复用旧结果
        if persisted and len(persisted) == len(plan.steps):
            logger.info("[DagDispatcher] 会话 %s 历史检查点已全部完结，判定为新轮次计划，跳过检查点恢复",
                        context.session_id)
            return {}, [], []

        if persisted:
            logger.info("[DagDispatcher] 会话 %s 恢复 %d 个未完结检查点: %s", context.session_id,
                        len(persisted), sorted(persisted.keys()))
        steps = [AgentStep(step_index=i + 1, thought=f"Step #{sid} (检查点恢复)",
                           action=rec.assigned_node, observation=rec.inline_output or rec.brief_summary)
                 for i, (sid, rec) in enumerate(sorted(persisted.items()))]
        refs = [ref for rec in persisted.values() for ref in rec.output_memory_refs]
        return dict(persisted), steps, refs

    async def execute(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        active_ids = [aid for aid in self._resolver.list_active_ids() if aid != "plan_solve_agent"]
        if not active_ids:
            return AgentResponse(status=AgentStatus.FAILED, final_answer="",
                                 error_message="运行时无可用执行器")
        intent = self._intent_of(decision)
        self._step_runner.reset_counters()
        self._apply_phase_one_budget(intent)
        emit_planning_started()
        plan: ExecutionPlan = await self._planner.create_plan(context)
        resolution = self._apply_phase_two_budget(intent, plan)
        status_map = {s.step_id: "pending" for s in plan.steps}
        await emit_plan_created(plan, status_map, session_id=context.session_id, runtime_memory=self._memory)
        completed, all_steps, golden_refs = await self._restore_state(context, plan)
        replan_count = 0
        while True:
            if not plan.steps:
                return AgentResponse(status=AgentStatus.COMPLETED,
                                     final_answer=self._synthesize_answer(context.current_input, all_steps),
                                     steps=all_steps)
            batch, err_reason, batch_refs = await self._run_dag_batch(
                plan, status_map, context, decision, active_ids, prior_completed=completed)
            golden_refs.extend(batch_refs)
            # 仅将本批次新增完成的步骤追加到轨迹中
            for sid in sorted(batch.keys()):
                if sid not in completed:
                    rec = batch[sid]
                    completed[sid] = rec
                    all_steps.append(AgentStep(step_index=len(all_steps) + 1, thought=f"Step #{sid}",
                                               action=rec.assigned_node,
                                               observation=rec.inline_output or rec.brief_summary))
            if err_reason is None:
                if golden_refs and self._bus is not None:
                    await self._bus.publish(TaskVerifiedSuccessEvent(
                        session_id=context.session_id, plan_version=plan.plan_version,
                        task_summary=context.current_input[:160],
                        golden_info_ids=list(dict.fromkeys(golden_refs)),
                        budget_usage=self._budget_trace(resolution, replan_count)))
                return AgentResponse(status=AgentStatus.COMPLETED,
                                     final_answer=self._synthesize_answer(context.current_input, all_steps),
                                     steps=all_steps,
                                     metadata={"plan_version": plan.plan_version,
                                               "golden_refs": golden_refs})
            if replan_count >= self._max_replans:
                return AgentResponse(status=AgentStatus.FAILED, final_answer="",
                                     error_message=f"超出最大重规划上限 ({self._max_replans} 次): {err_reason}",
                                     steps=all_steps)

            replan_count += 1
            emit_replanning_started(plan.plan_version + 1)
            old_desc = {s.step_id: s.description for s in plan.steps}
            plan = await self._planner.replan(context, plan, all_steps, err_reason)
            # 仅保留步骤描述完全未变的已完成记录，描述已修改的步骤必须重新执行
            completed = {
                sid: rec for sid, rec in completed.items()
                if any(s.step_id == sid and s.description == old_desc.get(sid) for s in plan.steps)
            }
            resolution = self._apply_phase_two_budget(intent, plan)
            status_map = {s.step_id: "pending" for s in plan.steps}
            await emit_plan_created(plan, status_map, session_id=context.session_id, runtime_memory=self._memory)
