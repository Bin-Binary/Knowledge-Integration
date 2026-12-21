# infra/cybernetics/knowledge_evolution.py
"""二阶知识演化调控活动：候选经验 → 冻结事件 → 准入闸门 → 晋升为生产规则。

一阶活动纠行为（把跑偏的会话拉回阈值内），二阶活动纠规则（把候选判定标准本身
送进闸门验真）。二者不可合并：二阶若沿用一阶的“过期即丢弃”逻辑，就会把标准
基线当成数据基线反复回灌，导致判定尺度逐轮滑坡。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence

from infra.cybernetics.activity import BaseGovernorActivity
from infra.cybernetics.admission import KnowledgeAdmission
from infra.cybernetics.hooks.knowledge_gate import is_knowledge_candidate
from infra.cybernetics.models import ReducedEventSnapshot
from infra.cybernetics.pipeline import knowledge_evolution_phase
from infra.cybernetics.protocol import ControlRiskProfile, CulminationTrigger, OperationalMotive

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KnowledgeCandidateProcess:
    """[# Process] 候选知识资产在冻结前的开放状态：静态知识资产属低漂移档"""

    candidate: Any
    chronological_gradient_latch_time: float = field(default_factory=time.time)
    control_risk_profile: ControlRiskProfile = ControlRiskProfile.IMMUNE_OR_STATIC


def _unwrap_candidate(payload: Any) -> Any:
    """冻结事件与裸候选资产统一解包：闸门只认候选本体"""
    if is_knowledge_candidate(payload):
        return payload
    frozen = getattr(payload, "resultant_state", None)
    if is_knowledge_candidate(frozen):
        return frozen
    return payload


class KnowledgeGateGovernor(BaseGovernorActivity):
    """二阶调控活动：把“候选能否变成规则”的裁决权从业务组件收归控制论中枢"""

    def __init__(
        self,
        *,
        promote: Callable[[str], Any],
        ttl_by_risk: Optional[Mapping[str, float]] = None,
        on_counter_bite: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(
            motive=OperationalMotive.REVISE_RULES,
            ttl_by_risk=ttl_by_risk,
            on_counter_bite=on_counter_bite,
        )
        self._promote = promote

    def freeze(self, candidate: Any) -> ReducedEventSnapshot:
        """把候选资产冻结为不可变事件：闸门与晋升只读事件切片，禁止直接改写活对象"""
        return self.strip_dimension(
            KnowledgeCandidateProcess(candidate=candidate),
            trigger=CulminationTrigger.TARGET_ACHIEVED,
            resultant_state=candidate,
            spatial_span=(type(self).__name__, type(candidate).__name__),
        )

    @knowledge_evolution_phase()
    def admit(
        self,
        candidate: Any,
        *,
        verified_frames: Sequence[Any] = (),
        evidence_text: str = "",
    ) -> KnowledgeAdmission:
        """闸门准入：切面已拦截不合格候选（短路返回拒绝判定），此处只执行晋升"""
        target = _unwrap_candidate(candidate)
        frame_name = str(getattr(target, "frame_name", "") or "")
        receipt = self._promote(frame_name)
        logger.info("[Cybernetics:KnowledgeEvolution] 候选通过闸门并晋升: %s", frame_name)
        return KnowledgeAdmission(
            admitted=True,
            frame_name=frame_name,
            checks={"gate": "passed"},
            promoted=True,
            receipt=receipt,
        )

    @knowledge_evolution_phase(include_gate=False)
    def reinject_data_baseline(
        self,
        event: Any,
        *,
        now: Optional[float] = None,
        raise_on_expired: bool = False,
    ) -> Optional[dict[str, Any]]:
        """只允许数据基线回灌：标准基线若混入 imprint_legacy 会被护栏直接熔断"""
        return self.reinject_baseline(
            event, now=now, raise_on_expired=raise_on_expired
        )