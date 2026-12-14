# components/reflection/subscriber.py
"""反思 agent 的事件入口（D5）：订阅验真成功事件，异步触发预算卡挖掘。"""
from __future__ import annotations

import logging
from typing import Optional

from components.reflection.agent import BudgetReflectionAgent
from infra.event_bus import EventBusCatalog
from schemas.planning_events import TaskVerifiedSuccessEvent

logger = logging.getLogger(__name__)


@EventBusCatalog.subscribe(
    TaskVerifiedSuccessEvent,
    subscriber_id="reflection_agent.budget_card_writer",
    priority=30,
)
async def on_task_verified_budget_reflection(
    event: TaskVerifiedSuccessEvent,
    budget_reflection_agent: Optional[BudgetReflectionAgent] = None,
) -> None:
    """验真通过 -> 依据预算快照挖掘候选卡（异常由总线隔离，不影响主响应链路）"""
    if budget_reflection_agent is None or event.budget_usage is None:
        logger.debug("[BudgetReflection] 依赖或快照缺失，跳过本次反思")
        return

    artifact_id = await budget_reflection_agent.reflect(event.budget_usage, session_id=event.session_id)
    if artifact_id:
        logger.info(
            "[BudgetReflection] 会话 %s 反思完成，候选卡 %s",
            event.session_id,
            artifact_id,
        )