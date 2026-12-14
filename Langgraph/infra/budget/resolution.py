# /infra/budget/resolution.py
"""四级层级键预算解析（D11 / D14 / D15 / D16）。

契约（依赖倒置）：
- 本层只认识 BudgetCardSource（卡片来源）抽象，不认识 wiki / json / 静态表的具体形态；
- 来源由注册中心自发现并按 level 升序逐层回退，新增来源不改解析器；
- 门禁（confidence / sample_size）由解析器统一裁决，来源只负责"有卡就交卡"。
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple, runtime_checkable

from infra.budget.keys import (
    ComplexityPolicyProtocol,
    TaskTypeCatalogProtocol,
    derive_coarse_task_type,
    derive_complexity,
    derive_task_type,
    effective_complexity,
    has_drift,
)
from infra.param_binding import bind_kwargs

logger = logging.getLogger(__name__)

LEVEL_FINE = 0
LEVEL_COARSE = 1
LEVEL_POLICY = 2
LEVEL_STATIC = 3

PHASE_COARSE = "coarse"
PHASE_FINE = "fine"

_BUDGET_FIELDS: Tuple[str, ...] = (
    "max_rounds",
    "max_step_relays",
    "max_replans",
    "max_concurrency",
)


@dataclass(frozen=True)
class BudgetKey:
    """层级键三元组：task_type（细/粗）+ intent（裸粗键）+ effective_complexity"""

    task_type: str
    intent: str
    complexity: str

    @property
    def is_fine(self) -> bool:
        return "/" in self.task_type


@dataclass(frozen=True)
class BudgetCard:
    """来源交付的预算卡；None 字段表示"该来源不裁决此项"，交由前层或静态表兜底"""

    card_id: str
    max_rounds: Optional[int] = None
    max_step_relays: Optional[int] = None
    max_replans: Optional[int] = None
    max_concurrency: Optional[int] = None
    confidence: float = 1.0
    sample_size: int = 0
    policy_version: Optional[str] = None


@dataclass(frozen=True)
class BudgetPayload:
    """逐层累加的预算载荷（卡片非空字段覆盖前值，空字段保持前值）"""

    max_rounds: Optional[int] = None
    max_step_relays: Optional[int] = None
    max_replans: Optional[int] = None
    max_concurrency: Optional[int] = None

    def merged(self, card: BudgetCard) -> "BudgetPayload":
        updates = {
            field: getattr(card, field)
            for field in _BUDGET_FIELDS
            if getattr(card, field) is not None
        }
        return replace(self, **updates)


@dataclass(frozen=True)
class BudgetResolution:
    """解析结果（D14.3）：数值 + 来源溯源三元组（source / card_id / policy_version）"""

    max_rounds: int
    max_step_relays: int
    max_replans: int
    max_concurrency: int
    source: str
    task_type: str
    intent: str
    effective_complexity: str
    card_id: Optional[str] = None
    policy_version: Optional[str] = None
    declared_complexity: Optional[str] = None
    derived_complexity: Optional[str] = None


@runtime_checkable
class BudgetCardSource(Protocol):
    """预算卡来源最小契约：只声明层级与是否受门禁约束，交付卡片即可"""

    level: int
    requires_gate: bool

    def lookup(self, key: BudgetKey) -> Optional[BudgetCard]: ...


SourceFactory = Callable[..., Any]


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

    _FACTORIES: Dict[str, Tuple[int, bool, SourceFactory]] = {}
    _DISCOVERED: set[str] = set()

    @classmethod
    def register(
        cls, name: str, *, level: int, requires_gate: bool = True
    ) -> Callable[[SourceFactory], SourceFactory]:
        if not LEVEL_FINE <= level <= LEVEL_POLICY:
            raise ValueError(
                f"卡片来源层级必须在 {LEVEL_FINE}~{LEVEL_POLICY} 之间（level_3 为静态表兜底，不可注册）"
            )

        def _decorator(factory: SourceFactory) -> SourceFactory:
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


class BudgetResolver:
    """四级层级键解析器：level_0 细键卡 → level_1 粗键卡 → level_2 policy 种子 → level_3 静态表"""

    def __init__(
        self,
        *,
        catalog: TaskTypeCatalogProtocol,
        complexity_policy: ComplexityPolicyProtocol,
        defaults: BudgetPayload,
        static_rounds: Callable[[str], int],
        min_confidence: float = 0.7,
        min_sample_size: int = 20,
        sources: Sequence[BudgetCardSource] = (),
    ) -> None:
        if (
            defaults.max_step_relays is None
            or defaults.max_replans is None
            or defaults.max_concurrency is None
        ):
            raise ValueError(
                "BudgetResolver 初始化失败：defaults 必须提供 max_step_relays / max_replans / max_concurrency"
            )
        self._catalog = catalog
        self._complexity_policy = complexity_policy
        self._defaults = defaults
        self._static_rounds = static_rounds
        self._min_confidence = min_confidence
        self._min_sample_size = min_sample_size
        self._sources: List[BudgetCardSource] = sorted(list(sources), key=lambda source: source.level)

    def resolve_for_intent(self, intent: Any) -> BudgetResolution:
        """相位 1：plan 尚不存在，只能吃粗键；level_0 细键卡物理跳过"""
        key = BudgetKey(
            task_type=derive_coarse_task_type(intent, self._catalog),
            intent=derive_coarse_task_type(intent, self._catalog),
            complexity=effective_complexity(None, None),
        )
        return self._resolve(key, phase=PHASE_COARSE)

    def resolve_for_plan(self, *, intent: Any, plan: Any) -> BudgetResolution:
        """相位 2：细键（intent + worker_sig）+ 结构派生复杂度，供 dispatcher / worker 消费"""
        steps = list(getattr(plan, "steps", []) or [])
        declared = getattr(plan, "declared_complexity", None)
        derived = derive_complexity(steps, self._complexity_policy)
        if has_drift(declared, derived):
            logger.warning(
                "[BudgetKey] complexity drift：declared=%s derived=%s（生效值取高，drift 供反思 agent 重算）",
                declared,
                derived,
            )
        key = BudgetKey(
            task_type=derive_task_type(intent, steps, self._catalog),
            intent=derive_coarse_task_type(intent, self._catalog),
            complexity=effective_complexity(declared, derived),
        )
        return self._resolve(key, phase=PHASE_FINE, declared=declared, derived=derived)

    def _resolve(
        self,
        key: BudgetKey,
        *,
        phase: str,
        declared: Optional[str] = None,
        derived: Optional[str] = None,
    ) -> BudgetResolution:
        payload = self._defaults
        source = f"level_{LEVEL_STATIC}"
        card_id: Optional[str] = None
        policy_version: Optional[str] = None

        for item in self._sources:
            if phase == PHASE_COARSE and item.level == LEVEL_FINE:
                continue
            lookup_key = replace(key, task_type=key.intent) if item.level == LEVEL_COARSE else key
            card = item.lookup(lookup_key)
            if card is None:
                continue
            if item.requires_gate and (
                card.confidence < self._min_confidence
                or card.sample_size < self._min_sample_size
            ):
                logger.debug(
                    "[BudgetResolve] level_%d 卡 '%s' 未过门禁，继续回退 (confidence=%.2f, sample=%d)",
                    item.level,
                    card.card_id,
                    card.confidence,
                    card.sample_size,
                )
                continue
            payload = payload.merged(card)
            source = f"level_{item.level}"
            card_id = card.card_id
            policy_version = card.policy_version
            break

        resolution = BudgetResolution(
            max_rounds=int(
                payload.max_rounds
                if payload.max_rounds is not None
                else self._static_rounds(key.complexity)
            ),
            max_step_relays=int(payload.max_step_relays),
            max_replans=int(payload.max_replans),
            max_concurrency=max(1, int(payload.max_concurrency)),
            source=source,
            task_type=key.task_type,
            intent=key.intent,
            effective_complexity=key.complexity,
            card_id=card_id,
            policy_version=policy_version,
            declared_complexity=declared,
            derived_complexity=derived,
        )
        self._warn_policy_drift(key, resolution)
        logger.info(
            "[BudgetResolve] task_type=%s complexity=%s source=%s card=%s policy_version=%s rounds=%d relays=%d replans=%d concurrency=%d",
            key.task_type,
            key.complexity,
            resolution.source,
            resolution.card_id,
            resolution.policy_version,
            resolution.max_rounds,
            resolution.max_step_relays,
            resolution.max_replans,
            resolution.max_concurrency,
        )
        return resolution

    def _warn_policy_drift(self, key: BudgetKey, resolution: BudgetResolution) -> None:
        """RAG 卡与 policy 种子冲突时以卡为准，同时记 drift 供反思 agent 重算"""
        if resolution.source != f"level_{LEVEL_FINE}" and resolution.source != f"level_{LEVEL_COARSE}":
            return
        for item in self._sources:
            if item.level != LEVEL_POLICY:
                continue
            card = item.lookup(key)
            if card is None:
                return
            conflicts = [
                field
                for field in _BUDGET_FIELDS
                if getattr(card, field) is not None
                and getattr(resolution, field) != getattr(card, field)
            ]
            if conflicts:
                logger.warning(
                    "[BudgetResolve] 卡片与 policy 种子冲突，以卡片为准并记 drift：fields=%s card=%s",
                    conflicts,
                    card.card_id,
                )
            return


__all__ = [
    "LEVEL_COARSE",
    "LEVEL_FINE",
    "LEVEL_POLICY",
    "LEVEL_STATIC",
    "PHASE_COARSE",
    "PHASE_FINE",
    "BudgetCard",
    "BudgetCardSource",
    "BudgetCardSourceRegistry",
    "BudgetKey",
    "BudgetPayload",
    "BudgetResolution",
    "BudgetResolver",
]