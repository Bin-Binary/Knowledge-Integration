# infra/cybernetics/hooks/contamination_guard.py
from __future__ import annotations

import logging
from typing import Any, List, Mapping, Optional, Sequence

from infra.cybernetics.hooks.registry import (
    CyberneticCallContext,
    CyberneticHook,
    CyberneticHookRegistry,
)
from infra.cybernetics.protocol import ImprintReflectionCounterBite

logger = logging.getLogger(__name__)

STANDARD_BASELINE_KEYS: Sequence[str] = (
    "judgement_criteria",
    "acceptance_standard",
    "evaluation_rubric",
    "quality_threshold",
    "gate_thresholds",
    "verdict_rules",
    "min_confidence",
    "admission_policy",
)
"""判定标准类基线键名：一旦被当作基线回灌，判定尺度就会随轮次自我滑坡"""

MAX_SCAN_DEPTH = 4


@CyberneticHookRegistry.register("contamination_guard")
class ContaminationGuardHook(CyberneticHook):
    """二阶自指护栏：知识演化环只允许重注入数据基线，禁止把标准基线写回为下一轮基准"""

    def __init__(self, standard_keys: Optional[Sequence[str]] = None) -> None:
        self._standard_keys = frozenset(standard_keys or STANDARD_BASELINE_KEYS)

    def _scan(self, payload: Any, depth: int = 0) -> List[str]:
        if depth > MAX_SCAN_DEPTH:
            return []
        if isinstance(payload, Mapping):
            hits: List[str] = []
            for key, value in payload.items():
                if str(key) in self._standard_keys:
                    hits.append(str(key))
                hits.extend(self._scan(value, depth + 1))
            return hits
        if isinstance(payload, (list, tuple, set, frozenset)):
            hits = []
            for item in payload:
                hits.extend(self._scan(item, depth + 1))
            return hits
        imprint = getattr(payload, "imprint_legacy", None)
        if imprint is not None:
            return self._scan(imprint, depth + 1)
        return []

    def before_call(self, ctx: CyberneticCallContext) -> None:
        for obj in (*ctx.args, *ctx.kwargs.values()):
            hits = self._scan(obj)
            if not hits:
                continue
            contaminated = sorted(set(hits))
            msg = (
                f"[Cybernetics:ContaminationGuard] 触发标准基线污染 ({ImprintReflectionCounterBite.__name__}) | "
                f"判定标准 {contaminated} 禁止随知识演化环回灌，仅允许重注入数据基线。"
            )
            logger.error(msg)
            raise ImprintReflectionCounterBite(msg)