# /infra/budget/resolution.py
"""四级层级键预算解析（D11 / D14 / D15 / D16）：动态资源袋值对象与来源注册中心。

契约（依赖倒置）：解析器只认识 BudgetCardSource 抽象，不认识 wiki / json 的具体形态；
来源由注册中心自发现并按 level 升序回退，新增来源不改解析器。
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple, runtime_checkable

from infra.budget.card import (
    BudgetCard, BudgetKey, BudgetPayload,
    fold_allocations, promote_legacy_rounds, sanitize_allocations,
)
from infra.budget.keys import (
    ComplexityPolicyProtocol, TaskTypeCatalogProtocol, derive_coarse_task_type,
    derive_complexity, derive_task_type, effective_complexity, has_drift,
)
from infra.param_binding import bind_kwargs

logger = logging.getLogger(__name__)

LEVEL_FINE = 0
LEVEL_COARSE = 1
LEVEL_POLICY = 2
LEVEL_STATIC = 3

PHASE_COARSE = "coarse"
PHASE_FINE = "fine"


@dataclass(frozen=True, init=False)
class BudgetResolution:
    """解析结果（D14.3）：动态资源袋 + 来源溯源三元组（source / card_id / policy_version）"""

    allocations: Dict[str, Any]
    source: str
    task_type: str
    intent: str
    effective_complexity: str
    card_id: Optional[str]
    policy_version: Optional[str]
    declared_complexity: Optional[str]
    derived_complexity: Optional[str]
    static_rounds: int

    def __init__(
        self,
        allocations: Optional[Mapping[str, Any]] = None,
        *,
        source: str = "",
        task_type: str = "",
        intent: str = "",
        effective_complexity: str = "medium",
        card_id: Optional[str] = None,
        policy_version: Optional[str] = None,
        declared_complexity: Optional[str] = None,
        derived_complexity: Optional[str] = None,
        static_rounds: int = 0,
        allowed_keys: Optional[Sequence[str]] = None,
        **legacy: Any,
    ) -> None:
        bag = promote_legacy_rounds(
            sanitize_allocations(fold_allocations(allocations, legacy), allowed_keys, origin="resolution")
        )
        object.__setattr__(self, "allocations", bag)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "task_type", task_type)
        object.__setattr__(self, "intent", intent)
        object.__setattr__(self, "effective_complexity", effective_complexity)
        object.__setattr__(self, "card_id", card_id)
        object.__setattr__(self, "policy_version", policy_version)
        object.__setattr__(self, "declared_complexity", declared_complexity)
        object.__setattr__(self, "derived_complexity", derived_complexity)
        object.__setattr__(self, "static_rounds", int(static_rounds))

    def value(self, key: str, default: Any = None) -> Any:
        """按业务键取值：未裁决项返回 default，调用方自带零配置兜底"""
        return self.allocations.get(key, default)

    @property
    def max_rounds(self) -> int:
        """兼容只读视图：业务键 max_worker_rounds 优先，缺省回退静态复杂度表"""
        raw = self.allocations.get("max_worker_rounds")
        return int(self.static_rounds if raw is None else raw)

    @property
    def max_step_relays(self) -> int:
        return int(self.allocations.get("max_step_relays", 0))

    @property
    def max_replans(self) -> int:
        return int(self.allocations.get("max_replans", 0))

    @property
    def max_concurrency(self) -> int:
        return max(1, int(self.allocations.get("max_concurrency", 1)))

    def bind_to(self, target_fn: Callable[..., Any]) -> Dict[str, Any]:
        """签名自发现注入：只把目标函数声明过的键交出去，其余静默裁剪"""
        return bind_kwargs(target_fn, self.allocations)


@runtime_checkable
class BudgetCardSource(Protocol):
    """预算卡来源最小契约：只声明层级与是否受门禁约束，交付卡片即可"""

    level: int
    requires_gate: bool

    def lookup(self, key: BudgetKey) -> Optional[BudgetCard]: ...


@dataclass(frozen=True)
class _RegisteredSource:
    """注册中心包装：把注册期声明的层级/门禁与来源实例绑定，来源自身无需重复声明"""

    inner: Any
    level: int
    requires_gate: bool

    def lookup(self, key: BudgetKey) -> Optional[BudgetCard]:
        return self.inner.lookup(key)


class BudgetCardSourceRegistry:
    """预算卡来源注册中心（自发现）：新增来源只加注册工厂，解析器与装配层零改动"""

    _FACTORIES: Dict[str, Tuple[int, bool, Callable[..., Any]]] = {}
    _DISCOVERED: set[str] = set()

    @classmethod
    def register(cls, name: str, *, level: int, requires_gate: bool = True
                 ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if not LEVEL_FINE <= level <= LEVEL_POLICY:
            raise ValueError(
                f"卡片来源层级必须在 {LEVEL_FINE}~{LEVEL_POLICY} 之间（level_3 为静态表兜底，不可注册）"
            )

        def _decorator(factory: Callable[..., Any]) -> Callable[..., Any]:
            cls._FACTORIES[name] = (level, requires_gate, factory)
            return factory

        return _decorator

    @classmethod
    def discover(cls, package_name: str = "infra.budget.sources") -> None:
        if package_name in cls._DISCOVERED:
            return
        try:
            package = importlib.import_module(package_name)
        except ModuleNotFoundError:
            return
        for _, module_name, _ in pkgutil.iter_modules(package.__path__, prefix=f"{package_name}."):
            if not module_name.rsplit(".", 1)[-1].startswith("_"):
                importlib.import_module(module_name)
        cls._DISCOVERED.add(package_name)

    @classmethod
    def registered_names(cls) -> List[str]:
        cls.discover()
        return sorted(cls._FACTORIES)

    @classmethod
    def build_all(cls, **params: Any) -> List[BudgetCardSource]:
        """实例化全部来源：工厂参数按签名自适应裁剪，多余候选静默丢弃"""
        cls.discover()
        built: List[BudgetCardSource] = []
        for name in sorted(cls._FACTORIES):
            level, requires_gate, factory = cls._FACTORIES[name]
            try:
                inner = factory(**bind_kwargs(factory, params))
            except Exception as exc:
                logger.warning("[BudgetSources] 来源 '%s' 构造失败，已跳过: %s", name, exc)
                continue
            built.append(_RegisteredSource(inner=inner, level=level, requires_gate=requires_gate))
        return sorted(built, key=lambda source: source.level)


__all__ = [
    "LEVEL_COARSE", "LEVEL_FINE", "LEVEL_POLICY", "LEVEL_STATIC", "PHASE_COARSE", "PHASE_FINE",
    "BudgetCard", "BudgetCardSource", "BudgetCardSourceRegistry", "BudgetKey", "BudgetPayload",
    "BudgetResolution", "sanitize_allocations",]