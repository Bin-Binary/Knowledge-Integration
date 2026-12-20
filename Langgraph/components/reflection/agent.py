# components/reflection/agent.py
"""反思 agent 的预算挖掘职责（D5）：验真事件 -> debug 候选预算卡。

边界：反思侧只有 `debug` 写权，`gold` / `release` 由三阶段治理规则强制只读，
因此候选卡的晋升永远走人工/审核通道，不会被自动生效。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Sequence

from components.reflection.budget_miner import mine_budget_card, render_budget_card
from infra.backends.factory import BackendFactory
from infra.budget.keys import TaskTypeCatalogProtocol, normalize_task_type_key
from infra.budget.resolution import BudgetKey
from infra.budget.sources.wiki_card import DEFAULT_LAYER, DEFAULT_STAGES, WikiBudgetCardSource
from schemas.planning_events import BudgetUsageTrace

logger = logging.getLogger(__name__)

DEBUG_STAGE = "debug"


class BudgetReflectionAgent:
    """把验真任务的预算消耗折算为候选卡并落盘 debug 区（纯确定性，无 LLM 裁决）"""

    def __init__(
        self,
        *,
        vault_root: Optional[str],
        catalog: Optional[TaskTypeCatalogProtocol] = None,
        write_stage: str = DEBUG_STAGE,
        layer: str = DEFAULT_LAYER,
        read_stages: Sequence[str] = DEFAULT_STAGES,
        policy_version: Optional[str] = None,
    ) -> None:
        self._root = Path(vault_root).expanduser() if vault_root else None
        self._catalog = catalog
        self._stage = write_stage
        self._layer = layer
        self._policy_version = policy_version
        self._cards = WikiBudgetCardSource(
            str(self._root) if self._root else None,
            stages=read_stages,
            layer=layer,
        )
        self._guard = (
            BackendFactory.create_guard(
                "wiki_restricted", workspace_root=self._root, allowed_roots=[self._root]
            )
            if self._root is not None
            else None
        )
        self._backend = (
            BackendFactory.create("wiki_restricted", workspace_root=self._root, allowed_roots=[self._root])
            if self._root is not None
            else None
        )

    @property
    def enabled(self) -> bool:
        return self._backend is not None and self._guard is not None and self._catalog is not None

    async def reflect(self, trace: BudgetUsageTrace, *, session_id: str = "default_session") -> Optional[str]:
        """单次反思：快照 -> 候选值 -> 落盘 debug 区；返回落盘 artifact_id（跳过时返回 None）"""
        if not self.enabled:
            return None

        task_type = normalize_task_type_key(getattr(trace, "task_type", "") or "")
        if not task_type:
            return None
        coarse = task_type.split("/")[0]
        if not self._catalog.is_registered(coarse):
            logger.debug("[BudgetReflection] 任务类型 '%s' 未注册，跳过候选卡挖掘", task_type)
            return None

        key = BudgetKey(
            task_type=task_type,
            intent=str(getattr(trace, "intent", "") or coarse),
            complexity=str(getattr(trace, "complexity", "") or "medium"),
        )
        existing = self._cards.lookup(key)
        draft = mine_budget_card(trace, existing=existing, policy_version=self._policy_version)
        if draft is None:
            return None

        content = render_budget_card(
            draft,
            session_id=session_id,
            source=str(getattr(trace, "source", "") or ""),
        )
        return await self._persist(draft.artifact_id, content)

    async def _persist(self, artifact_id: str, content: str) -> Optional[str]:
        if self._root is None or self._backend is None or self._guard is None:
            return None

        target = f"/{self._stage}/{self._layer}/{artifact_id}.md"
        try:
            resolved = self._guard.resolve_and_validate(target, operation="write")
        except (PermissionError, ValueError, OSError) as exc:
            logger.warning("[BudgetReflection] 候选卡写入被治理规则拒绝 %s: %s", artifact_id, exc)
            return None

        try:
            resolved.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("[BudgetReflection] 候选目录创建失败 %s: %s", resolved.parent, exc)
            return None

        result = await self._backend.awrite(target, content)
        error = getattr(result, "error", None)
        if error:
            logger.warning("[BudgetReflection] 候选卡写入被治理规则拒绝 %s: %s", artifact_id, error)
            return None
        logger.info("[BudgetReflection] 已落盘候选预算卡 %s", artifact_id)
        return artifact_id


__all__ = ["BudgetReflectionAgent", "DEBUG_STAGE"]