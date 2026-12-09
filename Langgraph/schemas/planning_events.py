# /schemas/planning_events.py
from __future__ import annotations

from typing import List, Optional

from pydantic import Field

from infra.event_bus import BaseBusEvent


class PlanUpdatedEvent(BaseBusEvent):
    """Plan 统筹者发布新计划或动态重规划事件（严格 Pass-by-Reference，仅传递 plan_ref 句柄）"""

    plan_ref: str = Field(description="外置落盘的 ExecutionPlan 快照引用句柄（如 info_plan_xxx）")
    goal: str = Field(default="", max_length=240, description="任务总体目标摘要")
    step_count: int = Field(default=0, ge=0, description="计划包含的原子步骤总数")


class TodoCompletedEvent(BaseBusEvent):
    """一次性原子子代理完成单步后发布 -> 驱动 Dispatcher 解锁依赖 & Plan 更新检查点"""

    step_id: int = Field(..., ge=1, description="已完成的步骤唯一递增编号")
    assigned_node: str = Field(..., min_length=1, description="执行该步骤的原子执行器 ID")
    output_memory_refs: List[str] = Field(default_factory=list)
    brief_summary: str = Field(default="", max_length=240)


class TodoFailedEvent(BaseBusEvent):
    """原子步骤执行失败或超时 -> 驱动 Plan 触发局部/全局重规划"""

    step_id: int = Field(..., ge=1, description="执行失败的步骤唯一递增编号")
    assigned_node: str = Field(..., min_length=1, description="执行该步骤的原子执行器 ID")
    error_ref: str = Field(description="错误详情或引用句柄")
    retry_count: int = Field(default=0, ge=0)


class EnvironmentAlertEvent(BaseBusEvent):
    """外部环境/文件变更告警 -> 驱动 Dispatcher 挂起旧版任务 & Plan 塑性校准"""

    alert_type: str
    error_ref: str = Field(default="")


class TaskVerifiedSuccessEvent(BaseBusEvent):
    """全局任务通过真实执行验真门禁 -> 驱动轨道二后台异步提炼沉淀至 20_wiki/debug/"""

    task_summary: str
    golden_info_ids: List[str] = Field(default_factory=list)
    overrides_baseline: Optional[str] = Field(default=None)
