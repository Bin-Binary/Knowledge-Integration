# infra/cybernetics/models.py
"""控制论闭环纯数据载体（严禁依赖 LangChain，仅依赖标准库 + protocol）。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, Tuple

from infra.cybernetics.protocol import ControlRiskProfile, CulminationTrigger


@dataclass(frozen=True)
class CognitiveProcessSnapshot:
    """[# Process] 待剪切认知过程的不可变快照（满足 TargetProcess 契约）"""

    worker_name: str
    summary_payload: Dict[str, Any] = field(default_factory=dict)
    chronological_gradient_latch_time: float = field(default_factory=time.time)
    control_risk_profile: Any = ControlRiskProfile.PARAMETRIC_DYNAMIC


@dataclass(frozen=True)
class ReducedEventSnapshot:
    """[# Event] 降维后的事件快照（满足 ReducedEvent 契约，纯字符串态状态）"""

    terminal_node_culmination: float
    resultant_state: str
    imprint_legacy: Dict[str, Any]
    trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED
    risk_profile_name: str = "PARAMETRIC_DYNAMIC"
    claimed_written_files: Tuple[str, ...] = ()


__all__ = ["CognitiveProcessSnapshot", "ReducedEventSnapshot"]