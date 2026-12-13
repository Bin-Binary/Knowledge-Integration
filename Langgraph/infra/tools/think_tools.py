# infra/tools/think_tools.py（精简对齐版）
from __future__ import annotations

import logging
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.observability import emit_component_status
from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)

_MAX_STATUS_PREVIEW_CHARS: int = 120


class _ReflectAndPlanInput(BaseModel):
    """通用深度思考与结构化推演工具入参 Schema"""

    thought: str = Field(
        description="对当前目标拆解、依赖拓扑、并发粒度、工具返回结果或异常原因的深度推演分析"
    )
    current_status: str = Field(description="当前阶段判断（如：全局任务拆解推演 / 异常根因分析 / 子任务进度评估）")
    next_actions: List[str] = Field(
        default_factory=list, description="接下来打算采取的 1~3 个具体行动或拆解要点"
    )


@ToolProviderCatalog.register_provider(provider_id="think_tools", priority=10)
class ThinkToolProvider:
    """统一无副作用思考工具提供者（供全局 Planner 与原子 Worker 共享推演台）"""

    def __init__(
        self,
        runtime_memory: Optional[object] = None,
        think_allowed_agents: Optional[Sequence[str]] = None,
    ) -> None:
        _ = runtime_memory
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
        plan_suffix = (
            f" | 要点: {' -> '.join(a.strip() for a in next_actions if a.strip())}" if next_actions else ""
        )
        emit_component_status(f"💭 **[深度思考]** {current_status.strip()}（{preview}）{plan_suffix}\n")
        return "Thought recorded in context. Proceed to submit ExecutionPlan or call next tool."

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                func=self._reflect_and_plan,
                name="think__reflect_and_plan",
                description=(
                    "【无副作用深度思考工具】在拆解复杂多模块 DAG 拓扑、权衡并行粒度或分析报错前调用，"
                    "用于梳理步骤依赖关系，不修改任何外部状态。"
                ),
                args_schema=_ReflectAndPlanInput,
            )
        ]
