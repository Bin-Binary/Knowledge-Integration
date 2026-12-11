# /components/planning/registry.py
from __future__ import annotations

import importlib
import inspect
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Type

from protocols import PlannerProtocol


@dataclass(frozen=True)
class PlannerStrategySpec:
    strategy_id: str
    planner_cls: Type[PlannerProtocol]
    description: str = ""
    priority: int = 50


class PlannerStrategyRegistry:
    """
    可拔插规划策略自发现注册表（实现 PlannerProtocol 的策略实例工厂）。
    横向新增规划范式只需新建模块并装饰 @PlannerStrategyRegistry.register(...)。
    """

    _STRATEGIES: Dict[str, PlannerStrategySpec] = {}
    _discovered: bool = False

    @classmethod
    def register(
        cls,
        strategy_id: str,
        *,
        description: str = "",
        priority: int = 50,
    ) -> Callable[[Type[PlannerProtocol]], Type[PlannerProtocol]]:
        def _decorator(planner_cls: Type[PlannerProtocol]) -> Type[PlannerProtocol]:
            cls._STRATEGIES[strategy_id] = PlannerStrategySpec(
                strategy_id=strategy_id,
                planner_cls=planner_cls,
                description=description,
                priority=priority,
            )
            return planner_cls

        return _decorator

    @classmethod
    def discover(cls, package_name: str = "components.planning.strategies") -> None:
        if cls._discovered:
            return
        pkg = importlib.import_module(package_name)
        for _, mod_name, _ in pkgutil.iter_modules(pkg.__path__, prefix=f"{package_name}."):
            if not mod_name.rsplit(".", 1)[-1].startswith("_"):
                importlib.import_module(mod_name)
        cls._discovered = True

    @classmethod
    def list_strategies(cls) -> Dict[str, PlannerStrategySpec]:
        cls.discover()
        return dict(sorted(cls._STRATEGIES.items(), key=lambda item: item[1].priority))

    @classmethod
    def create(cls, strategy_id: Optional[str] = None, **available_deps: Any) -> PlannerProtocol:
        """按构造签名自动注入共享依赖并实例化指定的 PlannerProtocol 策略"""
        cls.discover()
        if not cls._STRATEGIES:
            raise RuntimeError("PlannerStrategyRegistry 中没有任何已注册的规划策略。")

        if strategy_id is None:
            spec = min(cls._STRATEGIES.values(), key=lambda s: s.priority)
        else:
            if strategy_id not in cls._STRATEGIES:
                raise KeyError(
                    f"未找到规划策略 '{strategy_id}'，当前可用: {list(cls._STRATEGIES.keys())}"
                )
            spec = cls._STRATEGIES[strategy_id]

        sig = inspect.signature(spec.planner_cls.__init__)
        init_kwargs: Dict[str, Any] = {}
        accepts_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
        for param_name, param in sig.parameters.items():
            if param_name == "self":
                continue
            if param_name in available_deps:
                init_kwargs[param_name] = available_deps[param_name]
            elif param.default is inspect.Parameter.empty and not accepts_var_kw:
                raise TypeError(
                    f"实例化规划策略 '{spec.strategy_id}' 缺少必需依赖参数: '{param_name}'"
                )

        if accepts_var_kw:
            for k, v in available_deps.items():
                init_kwargs.setdefault(k, v)

        return spec.planner_cls(**init_kwargs)

