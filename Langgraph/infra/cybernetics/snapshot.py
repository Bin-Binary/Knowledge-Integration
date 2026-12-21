# infra/cybernetics/snapshot.py
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, Generic, List, Tuple, TypeVar

from infra.cybernetics.protocol import DEFAULT_RISK_PROFILE_NAME, CulminationTrigger

T = TypeVar("T")


@dataclass(frozen=True)
class ExecutionCostSnapshot:
    """[Activity ➔ [Objective Fact]]: 捕获单次控制环的物理资源耗散代价"""

    spatial_span: List[str] = field(default_factory=list)           # 空间跨度（经过的节点/通道）
    temporal_span_seconds: float = 0.0                              # 时间跨度（实际执行耗时秒数）
    energy_dissipation: Dict[str, Any] = field(default_factory=dict)  # 算力代价（Token 消耗、轮次、重试摩擦）


@dataclass(frozen=True)
class ReducedEventSnapshot(Generic[T]):
    """
    [ReducedEvent 具体落地载体]：将开放过程（TargetProcess）坍缩冻结后的不可变事件切片。
    天然实现 ReducedEvent 协议，同时向调用方提供强类型的 resultant_state。
    本类是控制论闭环唯一的事件快照载体，严禁在其他模块重复定义同名类。
    """

    resultant_state: T
    terminal_node_culmination: float = field(default_factory=time.time)
    imprint_legacy: Dict[str, Any] = field(default_factory=dict)
    cost_fact: ExecutionCostSnapshot = field(default_factory=ExecutionCostSnapshot)
    trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED
    risk_profile_name: str = DEFAULT_RISK_PROFILE_NAME
    claimed_written_files: Tuple[str, ...] = ()


__all__ = ["ExecutionCostSnapshot", "ReducedEventSnapshot", "DEFAULT_RISK_PROFILE_NAME"]