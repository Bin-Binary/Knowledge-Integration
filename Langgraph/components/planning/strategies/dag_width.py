# components/planning/strategies/dag_width.py
"""DAG 并发宽度裁决（F16）：最大并行宽度核算、超宽打回与末轮串行化兜底。

纪律约束：
- 纯函数 + 不可变裁决结果，不持有任何状态，可被任意并发规划实例共享；
- 串行化只追加同层链式依赖，不丢弃任何步骤，保证「降并发不降交付」。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Sequence

from schemas.plan import ExecutionPlan, PlanStep


class WidthAction(str, Enum):
    """宽度裁决动作：接受 / 打回重规划 / 末轮串行化兜底"""

    ACCEPT = "accept"
    REJECT = "reject"
    SERIALIZE = "serialize"


@dataclass(frozen=True)
class PlanWidthVerdict:
    """宽度裁决结果：动作 + 实测宽度 + 可执行计划"""

    action: WidthAction
    width: int
    plan: ExecutionPlan


def _depth_map(steps: Sequence[PlanStep]) -> Dict[int, int]:
    """按依赖拓扑计算每个步骤的深度层（无依赖为 0 层）"""
    depth_map: Dict[int, int] = {}
    for step in sorted(steps, key=lambda s: s.step_id):
        deps = [depth_map[d] for d in step.depends_on if d in depth_map]
        depth_map[step.step_id] = (max(deps) + 1) if deps else 0
    return depth_map


def compute_parallel_width(steps: Sequence[PlanStep]) -> int:
    """计算 DAG 最大并行宽度（同层最多可并行步骤数）；宽度=1 即纯线性链"""
    if not steps:
        return 0
    layer_counts: Dict[int, int] = {}
    for depth in _depth_map(steps).values():
        layer_counts[depth] = layer_counts.get(depth, 0) + 1
    return max(layer_counts.values()) if layer_counts else 1


def serialize_overflow(steps: Sequence[PlanStep], max_concurrency: int) -> List[PlanStep]:
    """同层步骤数超并发上限时，把溢出步骤改为链式依赖，宽度收敛到上限且不丢步骤"""
    layers: Dict[int, List[int]] = {}
    for step_id, depth in _depth_map(steps).items():
        layers.setdefault(depth, []).append(step_id)
    chained: Dict[int, int] = {}
    for depth in sorted(layers):
        ids = sorted(layers[depth])
        for index in range(max_concurrency, len(ids)):
            chained[ids[index]] = ids[index - 1]
    if not chained:
        return list(steps)
    return [
        step.model_copy(update={"depends_on": sorted({*step.depends_on, chained[step.step_id]})})
        if step.step_id in chained
        else step
        for step in steps
    ]


def resolve_plan_width(
    plan: ExecutionPlan, *, max_concurrency: int, can_reject: bool
) -> PlanWidthVerdict:
    """裁决交卷计划宽度：超限优先打回重规划，无剩余轮次时串行化兜底后放行"""
    width = compute_parallel_width(plan.steps)
    if width <= max_concurrency:
        return PlanWidthVerdict(action=WidthAction.ACCEPT, width=width, plan=plan)
    if can_reject:
        return PlanWidthVerdict(action=WidthAction.REJECT, width=width, plan=plan)
    serialized = plan.model_copy(
        update={"steps": serialize_overflow(plan.steps, max_concurrency)}
    )
    return PlanWidthVerdict(action=WidthAction.SERIALIZE, width=width, plan=serialized)