# /infra/budget/card.py
"""层级键与预算卡值对象（D11 / D14 / D16）：纯数据结构 + 资源袋净化，零 IO。

键名口径：`max_worker_rounds` 为唯一业务键；旧卡上的 `max_rounds` 仅作只读兼容别名，
解析期统一提升为业务键，避免双轨写入导致旧卡数值被默认值覆盖。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import logging

logger = logging.getLogger(__name__)

_METADATA_KEYS: Tuple[str, ...] = (
    "task_type", "complexity", "confidence", "sample_size", "policy_version", "card_id", "source_stage",
)
_LEGACY_KEYS: Tuple[str, ...] = ("max_rounds",)
_KEY_ALIASES: Dict[str, Tuple[str, ...]] = {
    "max_rounds": ("max_worker_rounds",),
    "max_worker_rounds": ("max_rounds",),
}


def sanitize_allocations(
    raw: Optional[Mapping[str, Any]],
    allowed_keys: Optional[Sequence[str]] = None,
    *,
    origin: str = "",
) -> Dict[str, Any]:
    """资源袋净化：剥离元数据键与非数值项；allowed_keys 非空时丢弃未知键并告警"""
    allowed = set(allowed_keys) if allowed_keys else None
    result: Dict[str, Any] = {}
    for key, value in dict(raw or {}).items():
        if key in _METADATA_KEYS or value is None or isinstance(value, bool):
            continue
        if not isinstance(value, (int, float)):
            continue
        if allowed is not None and key not in allowed:
            logger.warning("[BudgetAllocations] %s 出现未知预算键 '%s'，已丢弃", origin or "allocations", key)
            continue
        result[key] = value
    return result


def fold_allocations(
    allocations: Optional[Mapping[str, Any]], legacy: Mapping[str, Any]
) -> Dict[str, Any]:
    """兼容旧式固定字段入参：显式关键字优先于资源袋同名字段"""
    merged = dict(allocations or {})
    merged.update({key: value for key, value in legacy.items() if value is not None})
    return merged


def promote_legacy_rounds(allocations: Dict[str, Any]) -> Dict[str, Any]:
    """旧键提升：卡面只写 legacy `max_rounds` 时统一折算为业务键，保证解析期单轨生效"""
    if "max_rounds" in allocations and "max_worker_rounds" not in allocations:
        allocations["max_worker_rounds"] = allocations.pop("max_rounds")
    return allocations


@dataclass(frozen=True)
class BudgetKey:
    """层级键三元组：task_type（细/粗）+ intent（裸粗键）+ effective_complexity"""

    task_type: str
    intent: str
    complexity: str

    @property
    def is_fine(self) -> bool:
        return "/" in self.task_type


@dataclass(frozen=True, init=False)
class BudgetCard:
    """来源交付的预算卡：只携带本层裁决的数值键，缺省键交由前层或静态表兜底"""

    card_id: str
    allocations: Dict[str, Any]
    confidence: float
    sample_size: int
    policy_version: Optional[str]

    def __init__(
        self,
        card_id: str,
        allocations: Optional[Mapping[str, Any]] = None,
        confidence: float = 1.0,
        sample_size: int = 0,
        policy_version: Optional[str] = None,
        **legacy: Any,
    ) -> None:
        object.__setattr__(self, "card_id", card_id)
        object.__setattr__(self, "allocations", fold_allocations(allocations, legacy))
        object.__setattr__(self, "confidence", confidence)
        object.__setattr__(self, "sample_size", sample_size)
        object.__setattr__(self, "policy_version", policy_version)

    def __getattr__(self, name: str) -> Any:
        """只读取数视图：业务键与 legacy 别名互通（老卡 max_rounds 与业务键 max_worker_rounds 等价）"""
        if name not in _KEY_ALIASES and name not in _LEGACY_KEYS:
            raise AttributeError(name)
        bag = object.__getattribute__(self, "allocations")
        for key in (name, *_KEY_ALIASES.get(name, ())):
            value = bag.get(key)
            if value is not None:
                return int(value)
        return None


@dataclass(frozen=True, init=False)
class BudgetPayload:
    """逐层累加的预算载荷：卡片非空键覆盖前值，缺省键保持前值"""

    allocations: Dict[str, Any]

    def __init__(self, allocations: Optional[Mapping[str, Any]] = None, **legacy: Any) -> None:
        object.__setattr__(self, "allocations", fold_allocations(allocations, legacy))

    def merged(self, card: BudgetCard, allowed_keys: Optional[Sequence[str]] = None) -> "BudgetPayload":
        updates = promote_legacy_rounds(
            sanitize_allocations(card.allocations, allowed_keys, origin=card.card_id)
        )
        return BudgetPayload({**self.allocations, **updates})


__all__ = [
    "BudgetCard", "BudgetKey", "BudgetPayload",
    "fold_allocations", "promote_legacy_rounds", "sanitize_allocations",
]