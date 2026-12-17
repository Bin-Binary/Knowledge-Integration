# components/planning/relay_handler.py
"""外层单步滚动接力治理：把接力熔断信号统一收敛为「时效校验 -> 基线重注入 -> 纯净上下文」闭环"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Mapping, Optional

from infra.cybernetics.activity import BaseGovernorActivity, resolve_risk_profile_name
from infra.cybernetics.models import ReducedEventSnapshot
from infra.cybernetics.protocol import CulminationTrigger, OperationalMotive
from infra.exceptions import ProcessCulminationRelaySignal
from components.planning.prompts import build_relay_handover_prompt
from schemas import RouteContext

logger = logging.getLogger(__name__)

EXPIRED_IMPRINT_WARNING = "[印记时效已过期，禁止采信旧记忆，必须重新核验工作区实际文件]"

_FALLBACK_TRIGGER = CulminationTrigger.ENTROPIC_FRICTION


class StepRelayGovernor:
    """[# Activity] REALIZE_AN_INTENTION 动机下的单步滚动接力调控者"""

    def __init__(
        self,
        *,
        max_step_relays: int = 8,
        ttl_by_risk: Optional[Mapping[str, float]] = None,
    ) -> None:
        self._max_step_relays = max(0, int(max_step_relays))
        self._governor = BaseGovernorActivity(
            motive=OperationalMotive.REALIZE_AN_INTENTION,
            ttl_by_risk=ttl_by_risk,
        )

    @property
    def max_step_relays(self) -> int:
        return self._max_step_relays

    @property
    def governor(self) -> BaseGovernorActivity:
        return self._governor

    @staticmethod
    def _resolve_trigger(raw: Any) -> CulminationTrigger:
        name = str(raw or "")
        return CulminationTrigger.__members__.get(name, _FALLBACK_TRIGGER)

    def _build_event(self, relay_sig: ProcessCulminationRelaySignal) -> ReducedEventSnapshot:
        imprint = dict(getattr(relay_sig, "imprint_legacy", None) or {})
        claimed = imprint.get("verified_files") or imprint.get("claimed_written_files") or ()
        if isinstance(claimed, str):
            claimed = (claimed,)
        return ReducedEventSnapshot(
            terminal_node_culmination=float(relay_sig.culminated_at),
            resultant_state=str(relay_sig.branch_name),
            imprint_legacy=imprint,
            trigger=self._resolve_trigger(relay_sig.trigger),
            risk_profile_name=resolve_risk_profile_name(
                getattr(relay_sig, "risk_profile", None)
            ),
            claimed_written_files=tuple(str(item) for item in claimed),
        )

    def prepare_next_relay(
        self,
        *,
        base_step_ctx: RouteContext,
        base_session_id: str,
        plan_version: int,
        step_id: int,
        relay_count: int,
        relay_sig: ProcessCulminationRelaySignal,
        relay_history: List[str],
    ) -> RouteContext:
        """在 Python 代码侧先行校验印记时效，再构造下一棒纯净接力上下文"""
        if relay_count > self._max_step_relays:
            raise RuntimeError(
                f"Step #{step_id} 超出最大单步滚动接力上限 ({self._max_step_relays} 次): "
                f"last_trigger={relay_sig.trigger}"
            )

        event = self._build_event(relay_sig)
        safe_imprint = self._governor.reinject_baseline(event)
        imprint_json = json.dumps(
            dict(getattr(relay_sig, "imprint_legacy", None) or {}),
            ensure_ascii=False,
            indent=2,
        )
        relay_history.append(
            f"- 第 {relay_count} 棒止损印记 ({relay_sig.branch_name}): {imprint_json}"
        )

        is_expired = safe_imprint is None
        if is_expired:
            logger.warning(
                "[StepRelayGovernor] 印记已过期 Step #%s 第 %s 棒 | branch=%s | trigger=%s，强制重新核验工作区",
                step_id, relay_count, relay_sig.branch_name, relay_sig.trigger,
            )
            written_files: tuple = ()
            read_files: tuple = ()
            remaining_todos: tuple = ()
        else:
            written_files = list(safe_imprint.get("verified_files") or []) or list(event.claimed_written_files)
            read_files = list(safe_imprint.get("read_files") or []) or list(event.imprint_legacy.get("read_files") or [])
            remaining_todos = list(safe_imprint.get("remaining_todos") or [])

        relay_input = build_relay_handover_prompt(
            base_input=base_step_ctx.current_input,
            relay_count=relay_count,
            max_relays=self._max_step_relays,
            branch_name=relay_sig.branch_name,
            trigger=relay_sig.trigger,
            imprint_json=imprint_json,
            is_expired=is_expired,
            written_files=written_files,
            read_files=read_files,
            remaining_todos=remaining_todos,
        )

        return base_step_ctx.model_copy(
            update={
                "session_id": (
                    f"{base_session_id}:v{plan_version}_s{step_id}_r{relay_count}_"
                    f"{uuid.uuid4().hex[:4]}"
                ),
                "current_input": relay_input,
            }
        )


__all__ = ["EXPIRED_IMPRINT_WARNING", "StepRelayGovernor"]
