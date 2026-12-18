"""Self-discovering plugin registry with signature based dependency injection."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Type

_PACKAGE = __package__ or "incident_triage"


class PluginRegistry:
    def __init__(self, kind: str, subpackage: str) -> None:
        self.kind = kind
        self.subpackage = subpackage
        self._plugins: Dict[str, Type[Any]] = {}
        self._descriptions: Dict[str, str] = {}
        self._discovered = False

    def register(self, name: str, description: str = "") -> Callable[[Type[Any]], Type[Any]]:
        def decorator(cls: Type[Any]) -> Type[Any]:
            existing = self._plugins.get(name)
            if existing is not None and existing is not cls:
                raise ValueError(f"{self.kind} '{name}' 重复注册: {existing.__name__} / {cls.__name__}")
            self._plugins[name] = cls
            self._descriptions[name] = description
            return cls

        return decorator

    def discover(self) -> "PluginRegistry":
        if self._discovered:
            return self
        package_dir = Path(__file__).parent / self.subpackage
        for info in pkgutil.iter_modules([str(package_dir)]):
            importlib.import_module(f"{_PACKAGE}.{self.subpackage}.{info.name}")
        self._discovered = True
        return self

    def create(self, name: str, context: Dict[str, Any]) -> Any:
        if not self._discovered:
            self.discover()
        cls = self._plugins.get(name)
        if cls is None:
            raise KeyError(f"未注册的 {self.kind}: '{name}'，可选: {self.names()}")
        signature = inspect.signature(cls.__init__)
        kwargs: Dict[str, Any] = {}
        for param_name, param in signature.parameters.items():
            if param_name == "self":
                continue
            if param_name in context:
                kwargs[param_name] = context[param_name]
            elif param.default is inspect.Parameter.empty:
                raise TypeError(f"{self.kind} '{name}' 缺少依赖 '{param_name}'")
        return cls(**kwargs)

    def names(self) -> List[str]:
        return sorted(self._plugins)

    def describe(self) -> Dict[str, str]:
        return dict(self._descriptions)

    def __contains__(self, name: str) -> bool:
        return name in self._plugins

    def __iter__(self) -> Iterator[str]:
        return iter(self.names())


TriageStageRegistry = PluginRegistry("stage", "stages")
ClassifierStrategyRegistry = PluginRegistry("strategy", "strategies")
