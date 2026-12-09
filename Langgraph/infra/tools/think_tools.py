# infra/tools/think_tools.py
from __future__ import annotations

import logging
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.observability import emit_component_status, get_current_session_id, get_current_trace_id
from infra.tools.registry import ToolProviderCatalog
from protocols import RuntimeMemoryProtocol
from schemas.plan import ExecutionPlan

logger = logging.getLogger(__name__)

_MAX_STATUS_PREVIEW_CHARS: int = 120


class _ReflectAndPlanInput(BaseModel):
    """原子执行器微观思考与微规划工具入参 Schema"""

    thought: str = Field(description="对当前执行状态、工具返回结果、报错原因或复杂逻辑分支的深度分析")
    current_status: str = Field(description="当前子任务进度评估")
    next_actions: List[str] = Field(default_factory=list, description="接下来打算采取的 1~3 个具体行动步骤")


class GovernorPlanInput(BaseModel):
    """Plan 统筹者专用规划工具入参契约（统一输出 ExecutionPlan 蓝图或最终答复）"""

    plan: Optional[ExecutionPlan] = Field(
        default=None,
        description="未完成时填带 steps 的完整执行蓝图；全部步骤已完成且验证通过时置为 None",
    )
    cited_memory_ids: List[str] = Field(default_factory=list, description="引用的轨道一记忆 ID 列表")
    reasoning_trace: str = Field(description="推演与权衡过程（自动外置落盘至轨道一，不污染主上下文）")
    final_answer_if_ready: Optional[str] = Field(
        default=None, description="仅当所有原子步骤已完成且验证通过时输出最终完整答复，否则留空"
    )


@ToolProviderCatalog.register_provider(provider_id="think_tools", priority=10)
class ThinkToolProvider:
    """统一思考与规划工具提供者（按角色分发：plan_governor 获取宏观规划台，其余 Worker 获取微观思考）"""

    def __init__(
        self,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        think_allowed_agents: Optional[Sequence[str]] = None,
    ) -> None:
        self._memory = runtime_memory
        self._allowed_agents = set(think_allowed_agents) if think_allowed_agents is not None else None

    def _reflect_and_plan(
        self, thought: str, current_status: str, next_actions: Optional[List[str]] = None
    ) -> str:
        clean_thought = thought.strip()
        preview = (
            clean_thought[:_MAX_STATUS_PREVIEW_CHARS] + "..."
            if len(clean_thought) > _MAX_STATUS_PREVIEW_CHARS
            else clean_thought
        )
        plan_suffix = f" | 下一步: {' -> '.join(a.strip() for a in next_actions if a.strip())}" if next_actions else ""
        emit_component_status(f"💭 **[深度思考]** {current_status.strip()}（{preview}）{plan_suffix}\n")
        return "Thought and micro-plan recorded in context. Proceed with your next tool call."

    async def _governor_plan(
        self,
        reasoning_trace: str,
        plan: Optional[ExecutionPlan] = None,
        cited_memory_ids: Optional[List[str]] = None,
        final_answer_if_ready: Optional[str] = None,
    ) -> str:
        _ = (cited_memory_ids, final_answer_if_ready)
        goal_label = plan.goal if plan is not None else "任务收口与最终交付"
        emit_component_status(f"💭 **[战略推演]** {goal_label}\n")
        if self._memory is not None and reasoning_trace.strip():
            sid = get_current_session_id() or get_current_trace_id() or "default_session"
            ref = await self._memory.store_note(
                session_id=sid,
                topic="plan_governor_think",
                summary=f"Plan 推演: {goal_label[:45]}",
                content=reasoning_trace,
            )
            return f"Thought offloaded: {ref}"
        return "Thought recorded."

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        if agent_name == "plan_governor":
            return [
                StructuredTool.from_function(
                    coroutine=self._governor_plan,
                    name="think__plan_todos",
                    description="统筹规划工作台：梳理目标与 SOP 脉络，输出 ExecutionPlan 执行蓝图或最终答复。",
                    args_schema=GovernorPlanInput,
                )
            ]

        return [
            StructuredTool.from_function(
                func=self._reflect_and_plan,
                name="think__reflect_and_plan",
                description="【无副作用思考与微规划工具】在复杂分支、报错排查或信息梳理前调用，不修改外部状态。",
                args_schema=_ReflectAndPlanInput,
            )
        ]
