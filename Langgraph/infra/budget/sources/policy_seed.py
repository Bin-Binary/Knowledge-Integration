# /infra/budget/sources/policy_seed.py
"""level_2 冷启动种子来源（D11）：只读离线快照，不做门禁。

种子是"冷启动兜底"，不是第二权威源：权威源是 20_wiki 结构化预算卡（level_0/level_1），
本来源只在卡片缺失或未过门禁时提供可用初值，避免新类型第一天无预算可用。
预算键自动发现：种子条目里除元数据外的数值字段全部进入资源袋。
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

from infra.budget.resolution import (
    LEVEL_POLICY,
    BudgetCard,
    BudgetCardSourceRegistry,
    BudgetKey,
    sanitize_allocations,
)

logger = logging.getLogger(__name__)

_SEED_SAMPLE_SIZE = 10**6


class PolicySeedSource:
    """按 (task_type, complexity) 取种子；细键 miss 时自动退化到裸 intent 键"""

    level = LEVEL_POLICY
    requires_gate = False

    def __init__(
        self,
        policy_path: Optional[str] = None,
        *,
        allowed_keys: Optional[Sequence[str]] = None,
    ) -> None:
        self._policy_version: Optional[str] = None
        self._entries: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._allowed_keys = list(allowed_keys) if allowed_keys else None
        if policy_path:
            self._load(Path(policy_path))

    def _load(self, path: Path) -> None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            logger.info("[BudgetPolicySeed] 种子文件不存在，level_2 保持空载: %s", path)
            return
        except json.JSONDecodeError as exc:
            logger.warning("[BudgetPolicySeed] 种子文件解析失败，level_2 保持空载: %s", exc)
            return
        version = str(payload.get("policy_version") or "").strip()
        self._policy_version = version or None
        for entry in payload.get("entries", []) or []:
            task_type = str(entry.get("task_type") or "").strip()
            complexity = str(entry.get("complexity") or "").strip().lower()
            if task_type and complexity:
                self._entries[(task_type, complexity)] = dict(entry)
        logger.info(
            "[BudgetPolicySeed] 载入 %d 条种子 (policy_version=%s)",
            len(self._entries),
            self._policy_version,
        )

    def lookup(self, key: BudgetKey) -> Optional[BudgetCard]:
        entry = self._entries.get((key.task_type, key.complexity))
        if entry is None:
            entry = self._entries.get((key.intent, key.complexity))
        if entry is None and key.task_type == key.intent:
            for fallback_comp in ("high", "medium", "low"):
                entry = self._entries.get((key.intent, fallback_comp))
                if entry is not None:
                    break
        if entry is None:
            return None
        card_id = f"policy_seed__{entry.get('task_type')}__{entry.get('complexity')}"
        allocations = sanitize_allocations(entry, self._allowed_keys, origin=card_id)
        if not allocations:
            logger.debug("[BudgetPolicySeed] 种子 '%s' 无可用预算数值，跳过", card_id)
            return None
        return BudgetCard(
            card_id=card_id,
            allocations=allocations,
            confidence=1.0,
            sample_size=_SEED_SAMPLE_SIZE,
            policy_version=self._policy_version,
        )


@BudgetCardSourceRegistry.register("policy_seed", level=LEVEL_POLICY, requires_gate=False)
def _build_policy_seed(
    policy_path: Optional[str] = None,
    allowed_keys: Optional[Sequence[str]] = None,
) -> PolicySeedSource:
    return PolicySeedSource(policy_path, allowed_keys=allowed_keys)


__all__ = ["PolicySeedSource"]