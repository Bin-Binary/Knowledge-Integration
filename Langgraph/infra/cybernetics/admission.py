# infra/cybernetics/admission.py
"""二阶知识演化的准入判定载体：切面与调控活动共享的纯数据契约（零依赖叶子模块）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Tuple


@dataclass(frozen=True)
class KnowledgeAdmission:
    """候选知识资产的闸门判定：拒绝时只带理由，准入时才带晋升凭据"""

    admitted: bool
    frame_name: str
    reasons: Tuple[str, ...] = ()
    checks: Dict[str, Any] = field(default_factory=dict)
    promoted: bool = False
    receipt: Any = None

    @property
    def rejected(self) -> bool:
        return not self.admitted


def reject_candidate(
    frame_name: str,
    reasons: Iterable[str],
    checks: Dict[str, Any] | None = None,
) -> KnowledgeAdmission:
    """构造拒绝判定：候选被拦在闸门外，未触碰存储层"""
    return KnowledgeAdmission(
        admitted=False,
        frame_name=frame_name,
        reasons=tuple(str(r) for r in reasons),
        checks=dict(checks or {}),
    )