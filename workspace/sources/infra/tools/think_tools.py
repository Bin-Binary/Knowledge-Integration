# infra/tools/think_tools.py
import logging
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.observability import emit_component_status
from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)

_MAX_STATUS_PREVIEW_CHARS: int = 120


class _ReflectAndPlanInput(BaseModel):
    """无副作用上下文思考与微规划工具入参 Schema"""

    thought: str = Field(
        description="对当前执行状态、工具返回结果、报错原因或复杂逻辑分支的深度分析与推理过程"
    )
    current_status: str = Field(
        description="当前子任务进度评估（如：'已完成目录扫描，定位到 3 个核心文件' 或 '脚本执行报错，需修正路径参数'）"
    )
    next_actions: List[str] = Field(
        default_factory=list,
        description="接下来打算采取的 1~3 个具体行动步骤（仅用于自身后续推理对齐，不直接触发执行）",
    )


@ToolProviderCatalog.register_provider(
    provider_id="think_tools",
    priority=10,
)
class ThinkToolProvider:
    """无副作用上下文内化思考与微规划工具提供者（Planning As Tool 轻量级插件）"""

    def __init__(
        self,
        think_allowed_agents: Optional[Sequence[str]] = None,
    ) -> None:
        # 使用独立参数名 think_allowed_agents，避免被全局业务工具的 allowed_agents 误拦截；默认对所有工具 Agent 开放
        self._allowed_agents = (
            set(think_allowed_agents) if think_allowed_agents is not None else None
        )

    def _reflect_and_plan(
        self,
        thought: str,
        current_status: str,
        next_actions: Optional[List[str]] = None,
    ) -> str:
        clean_thought = thought.strip()
        clean_status = current_status.strip()
        preview = (
            clean_thought[:_MAX_STATUS_PREVIEW_CHARS] + "..."
            if len(clean_thought) > _MAX_STATUS_PREVIEW_CHARS
            else clean_thought
        )
        plan_suffix = (
            f" | 下一步: {' -> '.join(a.strip() for a in next_actions if a.strip())}"
            if next_actions
            else ""
        )

        emit_component_status(
            f"💭 **[深度思考]** {clean_status}（{preview}）{plan_suffix}\n"
        )
        logger.debug(
            "[ThinkToolProvider] status=%s | next_actions=%s",
            clean_status,
            next_actions,
        )
        return "Thought and micro-plan recorded in context. Proceed with your next tool call."

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                func=self._reflect_and_plan,
                name="think__reflect_and_plan",
                description=(
                    "【无副作用思考与微规划工具】在遇到复杂逻辑分支、多步骤排查、工具报错需要调整策略，"
                    "或需要梳理大量检索信息再决定下一步工具调用前调用此工具。它不会修改任何外部状态，"
                    "仅用于将你的推理过程和后续微计划结构化写入上下文。"
                ),
                args_schema=_ReflectAndPlanInput,
            )
        ]
