# components/planning/telemetry.py
from __future__ import annotations

import json
import logging
from typing import Any, Dict, Mapping, Optional

from infra import emit_component_status
from protocols import RuntimeMemoryProtocol
from schemas.plan import ExecutionPlan, PlanStep

logger = logging.getLogger(__name__)


def build_plan_board(
    plan: ExecutionPlan,
    status_map: Mapping[int, str],
) -> Dict[str, Any]:
    """纯函数：根据当前计划与步骤状态映射构造前端看板全量快照（无副作用）"""
    return {
        "goal": plan.goal,
        "plan_version": plan.plan_version,
        "is_replan": plan.is_replan,
        "replan_count": plan.replan_count,
        "steps": [
            {
                "step_id": s.step_id,
                "description": s.description,
                "assigned_node": s.assigned_node,
                "depends_on": list(s.depends_on),
                "status": status_map.get(s.step_id, "pending"),
            }
            for s in plan.steps
        ],
    }


def emit_planning_started() -> None:
    emit_component_status("🧠 **[Planner]** 正在构建全局并发执行蓝图...\n")


def emit_replanning_started(next_version: int) -> None:
    emit_component_status(
        f"🔄 **[Evolve v{next_version}]** 捕获异常，正在塑性校准重规划...\n"
    )


async def _declare_risk_profile(
    runtime_memory: RuntimeMemoryProtocol, session_id: str, risk_profile: Any
) -> None:
    """把计划的时效风险档位声明给会话元数据，供磁盘 TTL GC 分档（缺能力则静默跳过）"""
    dispatch_op = getattr(runtime_memory, "dispatch_op", None)
    if dispatch_op is None:
        return
    try:
        await dispatch_op("declare_session_profile", session_id=session_id, risk_profile=risk_profile)
    except Exception as exc:
        logger.debug("[PlanTelemetry] risk_profile 声明跳过: %s", exc)


async def emit_plan_created(
    plan: ExecutionPlan,
    status_map: Mapping[int, str],
    *,
    session_id: Optional[str] = None,
    runtime_memory: Optional[RuntimeMemoryProtocol] = None,
) -> Optional[str]:
    """推送完整初始/重规划蓝图快照，输出完整 JSON 日志，并落盘至当前会话工作记忆"""
    board = build_plan_board(plan, status_map)
    board_json = json.dumps(board, ensure_ascii=False, indent=2)

    logger.info(
        "[PlanTelemetry] 📋 生成完整执行计划 (v%d, replan=%s):\n%s",
        plan.plan_version,
        plan.is_replan,
        board_json,
    )

    ref_handle: Optional[str] = None
    if runtime_memory is not None and session_id:
        try:
            ref_handle = await runtime_memory.store_note(
                session_id=session_id,
                topic=f"execution_plan_v{plan.plan_version}",
                summary=f"全局执行计划 v{plan.plan_version}（共 {len(plan.steps)} 步）：{plan.goal[:36]}",
                content=board_json,
            )
            emit_component_status(
                f"🧠 **[计划记忆落盘]** {ref_handle}\n",
                phase="memory_store",
            )
        except Exception as exc:
            logger.warning("[PlanTelemetry] 执行计划落盘工作记忆失败: %s", exc)
        # 档位声明独立于落盘结果：落盘失败不应连累 GC 分档依据
        await _declare_risk_profile(runtime_memory, session_id, plan.risk_profile)

    emit_component_status(
        f"📋 **[Plan v{plan.plan_version}]** 共 {len(plan.steps)} 个子步骤",
        phase="plan_created",
        component="dag_dispatcher",
        plan_board=board,
    )
    return ref_handle


def emit_step_progress(
    plan: ExecutionPlan,
    status_map: Mapping[int, str],
    step: PlanStep,
    *,
    phase: str,
    message: str,
) -> None:
    """推送单步状态变更后的全量看板快照（pending -> running -> completed / failed）"""
    board = build_plan_board(plan, status_map)
    emit_component_status(
        message,
        phase=phase,
        component="dag_dispatcher",
        plan_board=board,
    )
