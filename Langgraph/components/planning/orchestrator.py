# components/planning/orchestrator.py
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from components.planning.event_tracker import PlanExecutionMonitor
from components.planning.probing import (
    collect_governor_initial_context,
    collect_governor_probe_tools,
)
from components.planning.registry import PlannerStrategyRegistry
from components.planning.todo_board import TodoProgressBoard
from infra import emit_component_status, log_execution
from infra.event_bus import AsyncEventBus
from infra.tools.think_tools import GovernorPlanInput
from protocols import PlannerProtocol, RuntimeMemoryProtocol
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import AgentResponse, AgentStatus, AgentStep, RouteContext, RouteDecision
from schemas.plan import ExecutionPlan, PlanStep
from schemas.planning_events import (
    PlanUpdatedEvent,
    TaskVerifiedSuccessEvent,
    TodoCompletedEvent,
    TodoFailedEvent,
)

logger = logging.getLogger(__name__)

_MEMORY_REF_RE = re.compile(r"(info_[a-f0-9]{8,32})")

_GOVERNOR_SYS_PROMPT = """你是控制论规划统筹者（Plan Governor），只负责【宏观只读探测】、【生成全局执行蓝图】以及【根据执行反馈动态重规划】，不感知任何具体执行器。

### 一、探测阶段边界（最多 3 轮只读探测，禁止陷入微观细节）
你拥有以下两类工具能力（具体参数定义见工具 Schema）：
- **只读探测工具**：用于摸清环境目录拓扑、查阅命中的规程及其关联子规程的宏观结构；
- **规划工作台工具**：用于记录推演过程并输出全局执行计划或最终答复。

探测阶段必须遵守：
1. 仅查看目录层级、索引文档与规程骨架（包括规程内部引用的关联规程）；
2. **严禁逐个读取海量底层数据或实现明细正文**，微观执行工作全部拆解为独立子任务交由下游调度。

### 二、全局规划拆解准则
1. **抽象职责声明**：
   - 每个步骤的 `assigned_node` 字段仅填写该步骤的**抽象能力/阶段类型**（如“目录与数据勘探”、“文档创建与落盘”、“外部服务查询”、“最终归纳总结”），由下游调度者自动匹配具体执行器。

2. **高并发并行拆解铁律（严禁串行巨无霸单步）**：
   - 当目标涉及多个独立子单元、多个目标产物或批量同类操作时，**严禁合并为单个巨无霸步骤**；
   - 必须按独立子单元颗粒度拆分为多个无前置依赖（`depends_on: []`）的并行步骤（每步聚焦 1~2 个独立单元），以充分利用并发调度能力；
   - 仅当后置步骤明确依赖前置步骤的产物或检查点时，才在 `depends_on` 中声明前置步骤编号。

3. **契约透传与收口条件**：
   - 在每个步骤的描述中写清目标路径、规程约束与期望产出摘要，减少下游执行的重复摸索；
   - 仅当所有子步骤均已完成且验证通过时，将计划字段置空，并在最终答复字段中输出完整结果。
"""


@PlannerStrategyRegistry.register("event_driven", description="事件驱动三层解耦规划统筹者", priority=10)
class EventDrivenPlanOrchestrator(PlannerProtocol):
    """控制论规划统筹者（零调度器耦合，仅通过 AsyncEventBus 发布计划事件并监听状态重规划）"""

    def __init__(
        self,
        *,
        llm_client: Any,
        event_bus: AsyncEventBus,
        tool_registry: ToolRegistryProtocol,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        workspace_root: Optional[str] = None,
        max_explore_rounds: int = 3,
        max_replans: int = 3,
    ) -> None:
        self._llm = llm_client
        self._bus = event_bus
        self._tool_registry = tool_registry
        self._memory = runtime_memory
        self._skill_catalog = skill_catalog
        self._workspace_root = workspace_root
        self._max_explore_rounds = max(1, min(max_explore_rounds, 3))
        self._max_replans = max_replans

    def _probe_deps(self) -> Dict[str, Any]:
        return {
            "workspace_root": self._workspace_root,
            "runtime_memory": self._memory,
            "skill_catalog": self._skill_catalog,
        }

    async def _collect_governor_tools(self, *, allow_probe: bool) -> List[BaseTool]:
        all_tools = await self._tool_registry.get_tools_for_agent("plan_governor")
        tools: List[BaseTool] = [
            t
            for t in all_tools
            if t.name.startswith(("think__", "memory__", "skill__"))
            and t.name != "memory__promote_to_wiki_candidate"
        ]
        if allow_probe:
            tools.extend(collect_governor_probe_tools(**self._probe_deps()))
        return tools

    async def _run_governor_loop(self, prompt_body: str, *, allow_probe: bool = True) -> GovernorPlanInput:
        """执行统筹者循环：最多 max_explore_rounds 轮只读探测，随后强制调用规划工具收口"""
        safe_tools = await self._collect_governor_tools(allow_probe=allow_probe)
        plan_tool = next((t for t in safe_tools if t.name.startswith("think__")), None)
        plan_tool_name = plan_tool.name if plan_tool is not None else "think__plan_todos"

        tool_map = {t.name: t for t in safe_tools}
        raw_chat_model = getattr(self._llm, "chat_model", self._llm)
        messages: List[BaseMessage] = [
            SystemMessage(content=_GOVERNOR_SYS_PROMPT),
            HumanMessage(content=prompt_body),
        ]

        max_turns = (self._max_explore_rounds + 1) if (allow_probe and len(safe_tools) > 1) else 1
        for turn in range(1, max_turns + 1):
            is_final_turn = turn >= max_turns
            if is_final_turn:
                messages.append(
                    HumanMessage(
                        content="[SYSTEM] 探测轮次已达上限，请立即调用规划工作台工具输出完整全局执行计划或最终答复。"
                    )
                )
                runnable = raw_chat_model.bind_tools(safe_tools, tool_choice=plan_tool_name)
            else:
                runnable = raw_chat_model.bind_tools(safe_tools, tool_choice="any")

            ai_msg = await runnable.ainvoke(messages)
            messages.append(ai_msg)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []

            if not tool_calls:
                return GovernorPlanInput(
                    plan=None,
                    reasoning_trace="",
                    final_answer_if_ready=str(getattr(ai_msg, "content", "")),
                )

            for tc in tool_calls:
                t_name = tc.get("name", "")
                t_args = tc.get("args") or {}
                tc_id = str(tc.get("id", f"tc_{turn}_{t_name}"))

                if t_name == plan_tool_name:
                    if t_name in tool_map:
                        await tool_map[t_name].ainvoke(t_args)
                    return GovernorPlanInput.model_validate(t_args)

                if t_name in tool_map:
                    tool_obj = tool_map[t_name]
                    obs = (
                        await tool_obj.ainvoke(t_args)
                        if getattr(tool_obj, "coroutine", None) is not None
                        else tool_obj.invoke(t_args)
                    )
                else:
                    obs = f"Tool '{t_name}' not available"

                messages.append(ToolMessage(content=str(obs)[:4000], tool_call_id=tc_id, name=t_name))

        return GovernorPlanInput(plan=None, reasoning_trace="", final_answer_if_ready="")

    async def _persist_plan_to_memory(self, session_id: str, plan_version: int, plan: ExecutionPlan) -> str:
        """将生成的 ExecutionPlan 序列化直写轨道一 WorkingMemoryEngine，返回轻量 plan_ref 句柄"""
        if self._memory is None:
            return f"plan_v{plan_version}"
        raw_ref = await self._memory.store_note(
            session_id=session_id,
            topic=f"execution_plan_v{plan_version}",
            summary=f"ExecutionPlan v{plan_version}: {plan.goal[:45]} ({len(plan.steps)} steps)",
            content=plan.model_dump_json(indent=2),
        )
        matched = _MEMORY_REF_RE.findall(raw_ref)
        return matched[0] if matched else f"plan_v{plan_version}"

    async def create_plan(self, context: RouteContext) -> ExecutionPlan:
        """实现 PlannerProtocol.create_plan：受限只读探测后产出首版全局 ExecutionPlan"""
        initial_ctx = await collect_governor_initial_context(
            session_id=context.session_id,
            user_goal=context.current_input,
            **self._probe_deps(),
        )
        prompt_parts = [f"【用户目标】\n{context.current_input}"]
        if initial_ctx:
            prompt_parts.append(f"【前置环境与规程宏观脉络】\n{initial_ctx}")
        if context.rag_context:
            prompt_parts.append(f"【前置知识库参考】\n{context.rag_context}")

        think_out = await self._run_governor_loop("\n\n".join(prompt_parts), allow_probe=True)
        if think_out.plan is not None:
            return think_out.plan
        return ExecutionPlan(
            goal=context.current_input,
            steps=[
                PlanStep(
                    step_id=1,
                    description=context.current_input,
                    assigned_node="通用任务处理",
                )
            ],
        )

    async def replan(
        self,
        context: RouteContext,
        original_plan: ExecutionPlan,
        completed_steps: List[AgentStep],
        error_reason: str,
    ) -> ExecutionPlan:
        """实现 PlannerProtocol.replan：基于已完成进度与异常反馈进行塑性校准重规划"""
        done_lines = [
            f"- {s.thought} ({s.action}): {s.observation}" for s in completed_steps
        ]
        prompt_parts = [
            f"【用户总体目标】\n{original_plan.goal}",
            f"【已完成步骤摘要】\n{chr(10).join(done_lines) or '无'}",
            f"【异常反馈（请塑性校准，生成剩余未完成步骤的新 DAG）】\n{error_reason}",
        ]
        think_out = await self._run_governor_loop("\n\n".join(prompt_parts), allow_probe=False)
        if think_out.plan is not None:
            return think_out.plan.model_copy(
                update={"is_replan": True, "replan_count": original_plan.replan_count + 1}
            )
        return ExecutionPlan(
            goal=original_plan.goal,
            steps=[],
            is_replan=True,
            replan_count=original_plan.replan_count + 1,
        )
    @log_execution("EventDrivenPlanOrchestrator.execute")
    async def execute(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        initial_ctx = await collect_governor_initial_context(
            session_id=context.session_id,
            user_goal=context.current_input,
            **self._probe_deps(),
        )
        plan_version, replan_count = 0, 0
        completed_summaries: List[str] = []
        golden_refs: List[str] = []
        steps: List[AgentStep] = []
        error_feedback: Optional[str] = None

        dispatcher_ref = getattr(self._bus, "_deps", {}).get("dispatcher")

        try:
            while replan_count <= self._max_replans:
                plan_version += 1
                emit_component_status(f"🧠 **[Plan v{plan_version}]** 正在进行受限只读勘探与全局统筹拆解...\n")

                prompt_parts = [f"【用户目标】\n{context.current_input}"]
                if initial_ctx:
                    prompt_parts.append(f"【前置环境与规程宏观脉络】\n{initial_ctx}")
                if context.rag_context:
                    prompt_parts.append(f"【前置知识库参考】\n{context.rag_context}")
                if completed_summaries:
                    prompt_parts.append("【已完成步骤与引用句柄】\n" + "\n".join(completed_summaries))
                if error_feedback:
                    prompt_parts.append(
                        f"【异常反馈（请塑性校准，当前重规划次数={replan_count}）】\n{error_feedback}"
                    )

                think_out = await self._run_governor_loop(
                    "\n\n".join(prompt_parts), allow_probe=(plan_version == 1)
                )

                if think_out.plan is None or not think_out.plan.steps:
                    final_text = think_out.final_answer_if_ready or "\n".join(completed_summaries)
                    if golden_refs:
                        await self._bus.publish(
                            TaskVerifiedSuccessEvent(
                                session_id=context.session_id,
                                plan_version=plan_version,
                                task_summary=context.current_input[:160],
                                golden_info_ids=list(dict.fromkeys(golden_refs)),
                            )
                        )
                    return AgentResponse(
                        status=AgentStatus.COMPLETED,
                        final_answer=final_text,
                        steps=steps,
                        metadata={"plan_version": plan_version, "golden_refs": golden_refs},
                    )

                exec_plan = think_out.plan
                plan_ref = await self._persist_plan_to_memory(context.session_id, plan_version, exec_plan)

                board = TodoProgressBoard(
                    goal=exec_plan.goal,
                    plan_version=plan_version,
                    steps=exec_plan.steps,
                    session_id=context.session_id,
                )
                board.emit()

                if dispatcher_ref is not None and hasattr(dispatcher_ref, "register_session_runtime"):
                    dispatcher_ref.register_session_runtime(
                        context.session_id,
                        context=context,
                        decision=decision,
                        board=board,
                    )

                def _on_step_done(evt: TodoCompletedEvent) -> None:
                    board.mark_completed(evt.step_id, evt.brief_summary)

                def _on_step_fail(evt: TodoFailedEvent) -> None:
                    board.mark_failed(evt.step_id, evt.error_ref)

                monitor = PlanExecutionMonitor(
                    session_id=context.session_id,
                    plan_version=plan_version,
                    expected_step_ids={s.step_id for s in exec_plan.steps},
                    on_step_completed=_on_step_done,
                    on_step_failed=_on_step_fail,
                )

                plan_evt = PlanUpdatedEvent(
                    session_id=context.session_id,
                    plan_version=plan_version,
                    plan_ref=plan_ref,
                    goal=exec_plan.goal[:200],
                    step_count=len(exec_plan.steps),
                )

                # 统筹者仅发布 PlanUpdatedEvent，调度者订阅总线后全权接管选人与 DAG 调度
                ok_list, fail_list = await monitor.wait_until_settled(
                    publish_plan_coro=self._bus.publish(plan_evt)
                )

                for ok in ok_list:
                    golden_refs.extend(ok.output_memory_refs)
                    ref_s = f" [Refs: {', '.join(ok.output_memory_refs)}]" if ok.output_memory_refs else ""
                    completed_summaries.append(
                        f"- Step #{ok.step_id} ({ok.assigned_node}): {ok.brief_summary}{ref_s}"
                    )
                    steps.append(
                        AgentStep(
                            step_index=len(steps) + 1,
                            thought=f"Step #{ok.step_id}",
                            action=ok.assigned_node,
                            observation=ok.brief_summary,
                        )
                    )

                if fail_list:
                    replan_count += 1
                    error_feedback = "; ".join(f"Step #{f.step_id}: {f.error_ref}" for f in fail_list)
                    continue

                error_feedback = None
        finally:
            if dispatcher_ref is not None and hasattr(dispatcher_ref, "clear_session_runtime"):
                dispatcher_ref.clear_session_runtime(context.session_id)

        raise RuntimeError(f"超出最大动态重规划上限 ({self._max_replans} 次): {error_feedback}")
