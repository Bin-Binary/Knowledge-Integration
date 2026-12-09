# /components/planning/registry.py
from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Dict, Type

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PlannerStrategySpec:
    strategy_id: str
    strategy_cls: Type[Any]
    description: str
    priority: int = 50


class PlannerStrategyRegistry:
    """规划策略自发现注册表（横向扩展新规划范式：静态 DAG / 事件驱动 / 树搜索等）"""

    _STRATEGIES: Dict[str, PlannerStrategySpec] = {}
    _discovered: bool = False

    @classmethod
    def register(
        cls,
        strategy_id: str,
        description: str = "",
        *,
        priority: int = 50,
    ) -> Callable[[Type[Any]], Type[Any]]:
        def _decorator(strategy_cls: Type[Any]) -> Type[Any]:
            cls._STRATEGIES[strategy_id] = PlannerStrategySpec(
                strategy_id=strategy_id,
                strategy_cls=strategy_cls,
                description=description,
                priority=priority,
            )
            return strategy_cls

        return _decorator

    @classmethod
    def discover(cls, package_name: str = "components.planning") -> None:
        if cls._discovered:
            return
        try:
            pkg = importlib.import_module(package_name)
            pkg_path = getattr(pkg, "__path__", None)
            if pkg_path:
                for _, mod_name, _ in pkgutil.walk_packages(pkg_path, prefix=f"{package_name}."):
                    if not mod_name.rsplit(".", 1)[-1].startswith("_"):
                        importlib.import_module(mod_name)
        except ModuleNotFoundError as exc:
            logger.warning("[PlannerStrategyRegistry] 扫描包失败 '%s': %s", package_name, exc)
        cls._discovered = True

    @classmethod
    def create(cls, strategy_id: str, **available_deps: Any) -> Any:
        cls.discover()
        spec = cls._STRATEGIES.get(strategy_id)
        if spec is None:
            raise KeyError(
                f"未注册的规划策略 '{strategy_id}'，可用策略: {list(cls._STRATEGIES.keys())}"
            )
        sig = inspect.signature(spec.strategy_cls.__init__)
        init_kwargs = {
            k: v
            for k, v in available_deps.items()
            if k in sig.parameters and k != "self"
        }
        return spec.strategy_cls(**init_kwargs)
