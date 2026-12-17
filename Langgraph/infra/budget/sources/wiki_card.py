# /infra/budget/sources/wiki_card.py
"""level_0 / level_1 权威预算卡来源（D11 / D14 / D15）。

纯代码取数：按确定性 artifact_id 拼路径 + 解析 front-matter 的 `key: value` 行，
不调 LLM、不进 prompt，因此卡片数值不会成为模型的自由变量。
预算键自动发现：除元数据外的一切数值字段都进资源袋，未知键由白名单护栏告警丢弃。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

from infra.budget.keys import budget_card_artifact_id
from infra.budget.resolution import (
    LEVEL_COARSE,
    LEVEL_FINE,
    BudgetCard,
    BudgetCardSourceRegistry,
    BudgetKey,
    sanitize_allocations,
)

logger = logging.getLogger(__name__)

DEFAULT_STAGES: tuple[str, ...] = ("gold", "release", "debug")
DEFAULT_LAYER = "information"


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


def parse_budget_number(value: Any) -> Optional[Union[int, float]]:
    """标量转数值：整型优先，其次浮点，非法值返回 None"""
    if value is None or value == "":
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        pass
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def _to_card(
    artifact_id: str,
    fields: Dict[str, str],
    allowed_keys: Optional[Sequence[str]] = None,
) -> Optional[BudgetCard]:
    allocations = sanitize_allocations(
        {key: parse_budget_number(value) for key, value in fields.items()},
        allowed_keys,
        origin=artifact_id,
    )
    if not allocations:
        logger.debug("[BudgetWikiCard] 卡 '%s' 无可用预算数值字段，视为无效卡", artifact_id)
        return None
    return BudgetCard(
        card_id=artifact_id,
        allocations=allocations,
        confidence=float(parse_budget_number(fields.get("confidence")) or 0.0),
        sample_size=int(parse_budget_number(fields.get("sample_size")) or 0),
        policy_version=fields.get("policy_version") or None,
    )


class WikiBudgetCardSource:
    """按成熟度优先级（gold > release > debug）命中首张有效卡"""

    level = LEVEL_FINE
    requires_gate = True

    def __init__(
        self,
        vault_root: Optional[str] = None,
        *,
        stages: Sequence[str] = DEFAULT_STAGES,
        layer: str = DEFAULT_LAYER,
        allowed_keys: Optional[Sequence[str]] = None,
    ) -> None:
        self._vault_root = Path(vault_root).expanduser() if vault_root else None
        self._stages = tuple(stages)
        self._layer = layer
        self._allowed_keys = list(allowed_keys) if allowed_keys else None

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
            card = _to_card(artifact_id, parse_budget_card(text), self._allowed_keys)
            if card is not None:
                logger.debug("[BudgetWikiCard] 命中 %s/%s", stage, artifact_id)
                return card
        return None


@BudgetCardSourceRegistry.register("wiki_fine", level=LEVEL_FINE)
def _build_wiki_fine(
    vault_root: Optional[str] = None,
    stages: Optional[Sequence[str]] = None,
    layer: str = DEFAULT_LAYER,
    allowed_keys: Optional[Sequence[str]] = None,
) -> WikiBudgetCardSource:
    return WikiBudgetCardSource(
        vault_root, stages=stages or DEFAULT_STAGES, layer=layer, allowed_keys=allowed_keys
    )


@BudgetCardSourceRegistry.register("wiki_coarse", level=LEVEL_COARSE)
def _build_wiki_coarse(
    vault_root: Optional[str] = None,
    stages: Optional[Sequence[str]] = None,
    layer: str = DEFAULT_LAYER,
    allowed_keys: Optional[Sequence[str]] = None,
) -> WikiBudgetCardSource:
    return WikiBudgetCardSource(
        vault_root, stages=stages or DEFAULT_STAGES, layer=layer, allowed_keys=allowed_keys
    )


__all__ = ["WikiBudgetCardSource", "parse_budget_card", "parse_budget_number"]