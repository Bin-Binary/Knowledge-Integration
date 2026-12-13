# /components/internal_knowledge/memory/bus_subscriber.py
from __future__ import annotations

import logging
from typing import Optional

from infra.event_bus import EventBusCatalog
from protocols import RuntimeMemoryProtocol
from schemas.planning_events import EnvironmentAlertEvent, TaskVerifiedSuccessEvent

logger = logging.getLogger(__name__)


# @EventBusCatalog.subscribe(
#     TaskVerifiedSuccessEvent,
#     subscriber_id="isomorphic_memory.candidate_promoter",
#     priority=20,
# )
async def on_task_verified_success(
    event: TaskVerifiedSuccessEvent,
    runtime_memory: Optional[RuntimeMemoryProtocol] = None,
) -> None:
    """
    同构记忆体横向订阅插件（轨道二闭环入口）：
    监听 TaskVerifiedSuccessEvent，零阻塞主响应将验真通过的 golden_info_ids
    提交至全局知识库 20_wiki/debug/ 异步提炼四层图谱。
    """
    if runtime_memory is None:
        logger.debug("[MemoryBusSubscriber] runtime_memory 未注入，跳过后台沉淀")
        return
    if not event.golden_info_ids:
        return

    receipt = await runtime_memory.promote_to_wiki_candidate(
        session_id=event.session_id,
        info_ids=event.golden_info_ids,
        problem_context=event.task_summary,
    )
    logger.info(
        "[MemoryBusSubscriber] 验真闭环触发后台知识沉淀 (session=%s, plan_v=%d): %s",
        event.session_id,
        event.plan_version,
        receipt,
    )


@EventBusCatalog.subscribe(
    EnvironmentAlertEvent,
    subscriber_id="isomorphic_memory.environment_calibration",
    priority=10,
)
async def on_environment_alert(
    event: EnvironmentAlertEvent,
    runtime_memory: Optional[RuntimeMemoryProtocol] = None,
) -> None:
    """塑性校准：当外部环境发生重大变更告警时，记录告警快照供新版规划校准"""
    if runtime_memory is None:
        return
    await runtime_memory.store_note(
        session_id=event.session_id,
        topic=f"env_alert_v{event.plan_version}",
        summary=f"环境变更告警({event.alert_type})，旧版 plan_v{event.plan_version} 需校准",
        content=event.error_ref or f"Alert={event.alert_type} at plan_version={event.plan_version}",
    )
