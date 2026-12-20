# /schemas/planning_events.py
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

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


class BudgetUsageTrace(BaseModel):
    """预算解析快照 + 实际消耗（Pass-by-Reference 轻量载荷，供反思 agent 离线挖掘）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_type: str = Field(default="", description="D12 派生的任务类型（相位 2 细键或相位 1 粗键）")
    intent: str = Field(default="", description="裸粗键，用于 level_2 种子回退溯源")
    complexity: str = Field(default="medium", description="D13 生效复杂度（declared 与 derived 取高）")
    max_worker_rounds: int = Field(default=0, ge=0, description="单 worker ReAct 轮次上限（唯一业务键）")
    max_step_relays: int = Field(default=0, ge=0)
    max_replans: int = Field(default=0, ge=0)
    max_concurrency: int = Field(default=1, ge=1)
    replans_used: int = Field(default=0, ge=0, description="本次任务实际触发的重规划次数")
    relays_used: int = Field(default=0, ge=0, description="本次任务累计触发的单步滚动接力次数")
    observed_max_step_relays: int = Field(
        default=0, ge=0, description="单步实际发生的最大接力棒次（反思按单步口径收紧的唯一依据）"
    )
    rounds_used: Optional[int] = Field(default=None, ge=0, description="执行器回报的轮次消耗，缺省视为用满")
    prompt_tokens: int = Field(default=0, ge=0, description="本轮输入 token 累计（usage 自采）")
    cached_tokens: int = Field(default=0, ge=0, description="本轮命中前缀缓存的 token 累计")
    completion_tokens: int = Field(default=0, ge=0, description="本轮输出 token 累计")
    source: str = Field(default="", description="命中层级（level_0 ~ level_3），用于判断卡的权威度")
    card_id: Optional[str] = Field(default=None, description="命中卡片 artifact_id")
    policy_version: Optional[str] = Field(default=None, description="命中卡片的策略版本")

class TaskVerifiedSuccessEvent(BaseBusEvent):
    """全局任务通过真实执行验真门禁 -> 驱动轨道二后台异步提炼沉淀至 20_wiki/debug/"""

    task_summary: str
    golden_info_ids: List[str] = Field(default_factory=list)
    overrides_baseline: Optional[str] = Field(default=None)
    budget_usage: Optional[BudgetUsageTrace] = Field(default=None, description="本次任务的预算解析快照与实际消耗（D5 反思挖掘输入）")