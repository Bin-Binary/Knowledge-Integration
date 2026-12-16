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

        if safe_imprint is None:
            logger.warning(
                "[StepRelayGovernor] 印记已过期 Step #%s 第 %s 棒 | branch=%s | trigger=%s，强制重新核验工作区",
                step_id,
                relay_count,
                relay_sig.branch_name,
                relay_sig.trigger,
            )
            relay_input = (
                f"{base_step_ctx.current_input}\n\n"
                f"【单步滚动接力通知 (第 {relay_count}/{self._max_step_relays} 棒)】\n"
                f"前置执行分支 `{relay_sig.branch_name}` 因 `{relay_sig.trigger}` 已主动阶段性交卷，"
                f"但其阶段印记已超出时效墙（仅供定位线索，严禁直接采信）：\n"
                f"```json\n{imprint_json}\n```\n"
                f"**强制指令：**\n"
                f"1. {EXPIRED_IMPRINT_WARNING}\n"
                f"2. 请立即通过 `ls` / `glob` / `read_file` 重新核验工作区实际文件后，"
                f"再继续完成剩余未竟工作。"
            )
        else:
            verified_files = list(safe_imprint.get("verified_files") or []) or list(
                event.claimed_written_files
            )
            remaining_todos = list(safe_imprint.get("remaining_todos") or [])
            already_read_section = (
                "以下文件已在前置棒次中读取分析并已通过时效校验，**严禁重复读取**，"
                "请直接引用印记中的结论：\n"
                + "\n".join(f"  - {f}" for f in verified_files)
                if verified_files
                else "请从前置印记中提取已读取的文件清单，"
                "**严禁重复读取已分析过的文件**，直接引用印记中的结论继续推进。"
            )
            todo_section = (
                "\n待办清单（按时效校验有效，需逐项完成）：\n"
                + "\n".join(f"  - {t}" for t in remaining_todos)
                if remaining_todos
                else ""
            )
            relay_input = (
                f"{base_step_ctx.current_input}\n\n"
                f"【单步滚动接力通知 (第 {relay_count}/{self._max_step_relays} 棒)】\n"
                f"前置执行分支 `{relay_sig.branch_name}` 因 `{relay_sig.trigger}` 已主动阶段性交卷，"
                f"以下为已通过时效校验的阶段印记（包含已完成成果与待办清单）：\n"
                f"```json\n{imprint_json}\n```\n"
                f"**强制指令：**\n"
                f"1. {already_read_section}\n"
                f"2. 请直接基于上述基准继续完成剩余未竟工作。{todo_section}"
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