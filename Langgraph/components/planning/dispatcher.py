# components/planning/dispatcher.py
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field

from components.agents.registry import AgentPluginCatalog
from components.planning.todo_board import TodoProgressBoard
from infra.event_bus import AsyncEventBus, EventBusCatalog
from protocols import AgentResolverProtocol, RuntimeMemoryProtocol
from schemas import AgentStatus, RouteContext, RouteDecision
from schemas.plan import ExecutionPlan, PlanStep
from schemas.planning_events import (
    EnvironmentAlertEvent,
    PlanUpdatedEvent,
    TodoCompletedEvent,
    TodoFailedEvent,
)

logger = logging.getLogger(__name__)

_MEMORY_REF_RE = re.compile(r"(info_[a-f0-9]{8,32})")
_OFFLOAD_THRESHOLD_CHARS = 2_000

_DISPATCHER_SYS_PROMPT_TEMPLATE = """你是任务调度路由中枢（Task Dispatcher），负责根据每个计划步骤的任务描述与能力需求，从已注册的子代理花名册中为其匹配最合适的执行器。

当前可调度的子代理：{available_executors}

规则：
1. 为输入计划中的每一个 `step_id` 选择最匹配的子代理 ID（必须严格是上述字典的键名之一）；
2. 仅输出结构化路由映射，不要修改任务内容。
"""


class _StepRouteItem(BaseModel):
    step_id: int = Field(description="步骤编号")
    agent_id: str = Field(description="匹配到的子代理 ID")


class _BatchDispatchPlan(BaseModel):
    assignments: List[_StepRouteItem] = Field(default_factory=list)


@EventBusCatalog.subscribe(PlanUpdatedEvent, subscriber_id="task_dispatcher.on_plan_updated", priority=20)
async def _handle_plan_updated_event(
    event: PlanUpdatedEvent,
    dispatcher: Optional["TaskDispatcher"] = None,
) -> None:
    if dispatcher is not None:
        await dispatcher.on_plan_updated(event)


@EventBusCatalog.subscribe(EnvironmentAlertEvent, subscriber_id="task_dispatcher.on_env_alert", priority=10)
async def _handle_env_alert_event(
    event: EnvironmentAlertEvent,
    dispatcher: Optional["TaskDispatcher"] = None,
) -> None:
    if dispatcher is not None:
        dispatcher.invalidate_older_versions(event.session_id, event.plan_version + 1)


class TaskDispatcher:
    """
    事件驱动战术调度器（Dispatcher）：
    1. 订阅 PlanUpdatedEvent 后，从轨道一水合还原 ExecutionPlan；
    2. 唯一感知已注册可规划子代理花名册，通过调度者专属提示词与结构化 LLM 决策为每个步骤选定子代理；
    3. 独立维护 DAG 依赖队列并按并发信号量（max_concurrency=4）派生一次性原子执行器；
    4. 强制降维拦截：单步产物超过 2,000 chars 时自动旁路直写轨道一 WorkingMemoryEngine。
    """

    def __init__(
        self,
        *,
        resolver: AgentResolverProtocol,
        event_bus: AsyncEventBus,
        llm_client: Optional[Any] = None,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        max_concurrency: int = 4,
    ) -> None:
        self._resolver = resolver
        self._bus = event_bus
        self._llm = llm_client
        self._memory = runtime_memory
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._active_versions: Dict[str, int] = {}
        self._session_contexts: Dict[str, tuple[RouteContext, RouteDecision, Optional[TodoProgressBoard]]] = {}

    def register_session_runtime(
        self,
        session_id: str,
        *,
        context: RouteContext,
        decision: RouteDecision,
        board: Optional[TodoProgressBoard] = None,
    ) -> None:
        """注册当前会话的运行时上下文与看板句柄（供总线事件回调水合）"""
        self._session_contexts[session_id] = (context, decision, board)

    def clear_session_runtime(self, session_id: str) -> None:
        self._session_contexts.pop(session_id, None)

    def invalidate_older_versions(self, session_id: str, latest_version: int) -> None:
        self._active_versions[session_id] = max(
            self._active_versions.get(session_id, 0), latest_version
        )

    def _is_stale(self, session_id: str, plan_version: int) -> bool:
        return plan_version < self._active_versions.get(session_id, 0)

    def get_available_executors(self) -> Dict[str, str]:
        """动态从插件目录与运行时解析器汇聚所有已激活且可规划的子代理花名册"""
        AgentPluginCatalog.discover()
        all_specs = AgentPluginCatalog.all_specs()
        active_ids = list(getattr(self._resolver, "list_active_ids", lambda: ())())

        executors: Dict[str, str] = {}
        for aid in active_ids:
            spec = all_specs.get(aid)
            if spec is None:
                executors[aid] = aid
            elif spec.plannable:
                executors[aid] = spec.description
        return executors
    async def _hydrate_plan(self, event: PlanUpdatedEvent) -> ExecutionPlan:
        """从轨道一 WorkingMemoryEngine 通过 plan_ref 水合还原完整 ExecutionPlan"""
        if self._memory is None:
            raise RuntimeError("TaskDispatcher 缺少 runtime_memory，无法通过 plan_ref 水合 ExecutionPlan。")

        raw_text = await self._memory.read_refs(
            session_id=event.session_id,
            artifact_ids=[event.plan_ref],
        )
        if not raw_text:
            raise KeyError(f"无法从轨道一水合 ExecutionPlan: plan_ref='{event.plan_ref}'")

        json_start = raw_text.find("{")
        json_end = raw_text.rfind("}")
        if json_start == -1 or json_end == -1:
            raise ValueError(f"plan_ref='{event.plan_ref}' 内容格式非法，未找到 JSON 载荷")
        return ExecutionPlan.model_validate_json(raw_text[json_start : json_end + 1])


    async def _route_plan_steps(self, plan: ExecutionPlan) -> Dict[int, str]:
        """调度者根据自身提示词注入的子代理花名册，一次性为整张计划的所有步骤选定执行器"""
        available = self.get_available_executors()
        if not available:
            raise KeyError("当前运行时没有任何可调度的已注册子代理。")

        default_id = next(iter(available.keys()))
        if len(available) == 1 or self._llm is None:
            return {
                s.step_id: (s.assigned_node if s.assigned_node in available else default_id)
                for s in plan.steps
            }

        sys_prompt = _DISPATCHER_SYS_PROMPT_TEMPLATE.format(
            available_executors=json.dumps(available, ensure_ascii=False)
        )
        steps_payload = [
            {
                "step_id": s.step_id,
                "capability_hint": s.assigned_node,
                "description": s.description,
                "tool_hints": s.tool_hints,
            }
            for s in plan.steps
        ]
        user_prompt = (
            f"【全局目标】{plan.goal}\n"
            f"【待分配步骤清单】\n{json.dumps(steps_payload, ensure_ascii=False, indent=2)}"
        )

        try:
            if hasattr(self._llm, "generate_structured"):
                res: _BatchDispatchPlan = await self._llm.generate_structured(
                    [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    _BatchDispatchPlan,
                )
                mapping = {
                    item.step_id: (item.agent_id if item.agent_id in available else default_id)
                    for item in res.assignments
                }
            else:
                raw_model = getattr(self._llm, "chat_model", self._llm)
                structured_llm = raw_model.with_structured_output(_BatchDispatchPlan)
                res = await structured_llm.ainvoke(
                    [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ]
                )
                mapping = {
                    item.step_id: (item.agent_id if item.agent_id in available else default_id)
                    for item in res.assignments
                }
        except Exception as exc:
            logger.warning("[TaskDispatcher] LLM 路由分配异常，降级使用注册表匹配: %s", exc)
            mapping = {}

        for s in plan.steps:
            if s.step_id not in mapping:
                mapping[s.step_id] = s.assigned_node if s.assigned_node in available else default_id
        return mapping

    async def _offload_if_oversized(
        self,
        *,
        session_id: str,
        step: PlanStep,
        resolved_agent_id: str,
        raw_output: str,
    ) -> tuple[List[str], str]:
        """强制降维拦截器：提取已有 MemoryRef；若原文超过 2,000 字符且未外置，强制旁路直写轨道一"""
        existing_refs = list(dict.fromkeys(_MEMORY_REF_RE.findall(raw_output)))
        clean_text = raw_output.strip()

        if len(clean_text) <= _OFFLOAD_THRESHOLD_CHARS or self._memory is None:
            summary = clean_text[:180].replace("\n", " ")
            return existing_refs, summary

        first_line = next((ln.strip() for ln in clean_text.splitlines() if ln.strip()), "")
        brief = first_line[:60] or f"Step[{step.step_id}] 执行结果"
        ref_handle = await self._memory.store_note(
            session_id=session_id,
            topic=f"step_{step.step_id}_{resolved_agent_id}",
            summary=brief,
            content=clean_text,
        )
        new_refs = _MEMORY_REF_RE.findall(ref_handle)
        merged_refs = list(dict.fromkeys([*existing_refs, *new_refs]))
        logger.info(
            "[TaskDispatcher] 触发强制旁路降维: step_id=%s, 原长=%d chars -> refs=%s",
            step.step_id,
            len(clean_text),
            merged_refs,
        )
        return merged_refs, f"{brief}（已自动外置降维: {', '.join(merged_refs)}）"

    async def on_plan_updated(self, event: PlanUpdatedEvent) -> None:
        """响应总线 PlanUpdatedEvent：水合计划 -> 选子代理 -> 自主驱动 DAG 并发派发"""
        self.invalidate_older_versions(event.session_id, event.plan_version)
        runtime_pack = self._session_contexts.get(event.session_id)
        if runtime_pack is None:
            logger.warning("[TaskDispatcher] 收到 PlanUpdatedEvent 但会话 '%s' 未注册运行时上下文", event.session_id)
            return

        base_context, base_decision, board = runtime_pack
        try:
            plan = await self._hydrate_plan(event)
            assignments = await self._route_plan_steps(plan)
        except Exception as exc:
            logger.exception("[TaskDispatcher] 计划水合或路由分配失败: %s", exc)
            await self._bus.publish(
                TodoFailedEvent(
                    session_id=event.session_id,
                    plan_version=event.plan_version,
                    step_id=1,
                    assigned_node="task_dispatcher",
                    error_ref=f"调度水合失败: {exc}"[:300],
                )
            )
            return

        done_ids: Set[int] = set()
        step_outputs: Dict[int, List[str]] = {}
        pending: Dict[int, PlanStep] = {s.step_id: s for s in plan.steps}
        aborted = False

        async def _run_single(step: PlanStep) -> None:
            nonlocal aborted
            if self._is_stale(event.session_id, event.plan_version) or aborted:
                return

            resolved_agent_id = assignments[step.step_id]
            worker = self._resolver.get(resolved_agent_id)
            inherited_refs = [
                ref for dep in step.depends_on for ref in step_outputs.get(dep, [])
            ]

            prompt_lines = [
                f"【全局目标 (PlanRef: {event.plan_ref})】\n{plan.goal}",
                f"【单步原子指令 (Step #{step.step_id} | 职责: {step.assigned_node})】\n{step.description}",
            ]
            if step.expected_output:
                prompt_lines.append(f"【期望产出摘要】\n{step.expected_output}")
            if step.tool_hints:
                prompt_lines.append(f"【建议优先工具】\n{', '.join(step.tool_hints)}")

            prompt_lines.append(
                "【通用执行降级与路径规范】\n"
                "1. 所有文件读写操作必须使用相对虚拟路径（以 `/` 开头），禁止使用系统绝对盘符路径；\n"
                "2. 若参考规程中引用的辅助脚手架脚本在当前环境中不存在，严禁报错停机或请求人工介入，请直接依据规程定义的格式与结构契约使用原生文件工具完成创建与落盘。"
            )

            if inherited_refs:
                refs_json = json.dumps(list(dict.fromkeys(inherited_refs)), ensure_ascii=False)
                prompt_lines.append(
                    f"【前置依赖记忆引用句柄】\n请首轮立即调用 `memory__read_refs({refs_json})` 加载前序步骤完整原文。"
                )

            step_ctx = base_context.model_copy(update={"current_input": "\n\n".join(prompt_lines)})
            step_dec = base_decision.model_copy(update={"target_node": resolved_agent_id})

            async with self._semaphore:
                if self._is_stale(event.session_id, event.plan_version) or aborted:
                    return
                if board is not None:
                    board.mark_running(step.step_id)
                try:
                    resp = await worker.run(step_ctx, step_dec)
                    if resp.status == AgentStatus.FAILED:
                        raise RuntimeError(resp.error_message or f"Step #{step.step_id} returned FAILED")

                    out_refs, summary = await self._offload_if_oversized(
                        session_id=event.session_id,
                        step=step,
                        resolved_agent_id=resolved_agent_id,
                        raw_output=resp.final_answer or "",
                    )
                    done_ids.add(step.step_id)
                    step_outputs[step.step_id] = list(out_refs)
                    pending.pop(step.step_id, None)

                    await self._bus.publish(
                        TodoCompletedEvent(
                            session_id=event.session_id,
                            plan_version=event.plan_version,
                            step_id=step.step_id,
                            assigned_node=resolved_agent_id,
                            output_memory_refs=out_refs,
                            brief_summary=summary[:220],
                        )
                    )
                except Exception as exc:
                    if type(exc).__name__ == "GraphInterrupt":
                        raise
                    aborted = True
                    await self._bus.publish(
                        TodoFailedEvent(
                            session_id=event.session_id,
                            plan_version=event.plan_version,
                            step_id=step.step_id,
                            assigned_node=resolved_agent_id,
                            error_ref=str(exc)[:300],
                        )
                    )

        while pending and not aborted and not self._is_stale(event.session_id, event.plan_version):
            ready = [s for s in pending.values() if all(d in done_ids for d in s.depends_on)]
            if not ready:
                aborted = True
                await self._bus.publish(
                    TodoFailedEvent(
                        session_id=event.session_id,
                        plan_version=event.plan_version,
                        step_id=next(iter(pending.keys())),
                        assigned_node="task_dispatcher",
                        error_ref="ExecutionPlan DAG 存在循环依赖或未满足的前置步骤",
                    )
                )
                break
            await asyncio.gather(*(_run_single(s) for s in ready))
            