# /infra/budget/sources/wiki_card.py
"""level_0 / level_1 权威预算卡来源（D11 / D14 / D15）。

纯代码取数：按确定性 artifact_id 拼路径 + 解析 front-matter 的 `key: value` 行，
不调 LLM、不进 prompt，因此卡片数值不会成为模型的自由变量。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from infra.budget.keys import budget_card_artifact_id
from infra.budget.resolution import (
    LEVEL_COARSE,
    LEVEL_FINE,
    BudgetCard,
    BudgetCardSourceRegistry,
    BudgetKey,
)

logger = logging.getLogger(__name__)

DEFAULT_STAGES: tuple[str, ...] = ("gold", "release", "debug")
DEFAULT_LAYER = "information"

_BUDGET_FIELD_NAMES: tuple[str, ...] = (
    "max_rounds",
    "max_step_relays",
    "max_replans",
    "max_concurrency",
)


def _frontmatter_lines(text: str) -> list[str]:
    """仅取 `---` 包裹的 front-matter 区段，避免正文冒号行污染数值"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return lines[1:index]
    return []


def parse_budget_card(text: str) -> Dict[str, str]:
    """解析预算卡 front-matter：首个键值生效，引号自动剥离"""
    fields: Dict[str, str] = {}
    for raw in _frontmatter_lines(text):
        if ":" not in raw:
            continue
        key, _, value = raw.partition(":")
        key = key.strip()
        if not key or key in fields:
            continue
        fields[key] = value.strip().strip('"').strip("'")
    return fields


def _int_or_none(value: Optional[str]) -> Optional[int]:
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def _float_or(value: Optional[str], default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def _to_card(artifact_id: str, stage: str, fields: Dict[str, str]) -> Optional[BudgetCard]:
    if not any(name in fields for name in _BUDGET_FIELD_NAMES):
        logger.debug("[BudgetWikiCard] 卡 '%s' 无预算数值字段，视为无效卡", artifact_id)
        return None
    return BudgetCard(
        card_id=artifact_id,
        max_rounds=_int_or_none(fields.get("max_rounds")),
        max_step_relays=_int_or_none(fields.get("max_step_relays")),
        max_replans=_int_or_none(fields.get("max_replans")),
        max_concurrency=_int_or_none(fields.get("max_concurrency")),
        confidence=_float_or(fields.get("confidence"), 0.0),
        sample_size=_int_or_none(fields.get("sample_size")) or 0,
        policy_version=fields.get("policy_version") or None,
    )


class WikiBudgetCardSource:
    """按成熟度优先级（gold > release > debug）命中首张有效卡"""

    def __init__(
        self,
        vault_root: Optional[str] = None,
        *,
        stages: Sequence[str] = DEFAULT_STAGES,
        layer: str = DEFAULT_LAYER,
    ) -> None:
        self._vault_root = Path(vault_root).expanduser() if vault_root else None
        self._stages = tuple(stages)
        self._layer = layer

    def lookup(self, key: BudgetKey) -> Optional[BudgetCard]:
        if self._vault_root is None:
            return None
        artifact_id = budget_card_artifact_id(key.task_type, key.complexity)
        for stage in self._stages:
            path = self._vault_root / stage / self._layer / f"{artifact_id}.md"
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                logger.warning("[BudgetWikiCard] 读取卡片失败 %s: %s", path, exc)
                continue
            card = _to_card(artifact_id, stage, parse_budget_card(text))
            if card is not None:
                logger.debug("[BudgetWikiCard] 命中 %s/%s", stage, artifact_id)
                return card
        return None


@BudgetCardSourceRegistry.register("wiki_fine", level=LEVEL_FINE)
def _build_wiki_fine(
    vault_root: Optional[str] = None,
    stages: Optional[Sequence[str]] = None,
    layer: str = DEFAULT_LAYER,
) -> WikiBudgetCardSource:
    return WikiBudgetCardSource(vault_root, stages=stages or DEFAULT_STAGES, layer=layer)


@BudgetCardSourceRegistry.register("wiki_coarse", level=LEVEL_COARSE)
def _build_wiki_coarse(
    vault_root: Optional[str] = None,
    stages: Optional[Sequence[str]] = None,
    layer: str = DEFAULT_LAYER,
) -> WikiBudgetCardSource:
    return WikiBudgetCardSource(vault_root, stages=stages or DEFAULT_STAGES, layer=layer)


__all__ = ["WikiBudgetCardSource", "parse_budget_card"]