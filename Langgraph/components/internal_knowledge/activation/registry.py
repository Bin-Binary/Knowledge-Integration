# /components/internal_knowledge/activation/registry.py
"""三槽位激活算子注册中心：@register + pkgutil 自发现 + 按 __init__ 签名自动依赖注入。"""
from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, Optional, Set, Type, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")
PLUGINS_PACKAGE = "components.internal_knowledge.activation.plugins"


class ActivationStage(str, Enum):
    """激活流水线三槽位阶段枚举"""

    NORMALIZE = "normalize"
    CONVERGE = "converge"
    RENDER = "render"


@dataclass(frozen=True)
class _ActivationPluginEntry:
    """已注册算子条目（不可变）"""

    stage: ActivationStage
    name: str
    cls: Type[Any]
    is_default: bool


class ActivationPluginRegistry:
    """激活算子注册中心（自动扫描发现 + 按构造函数签名按需注入依赖）"""

    _registry: Dict[ActivationStage, Dict[str, _ActivationPluginEntry]] = {
        stage: {} for stage in ActivationStage
    }
    _discovered_packages: Set[str] = set()

    @classmethod
    def register(
        cls, stage: ActivationStage, name: str, is_default: bool = False
    ) -> Callable[[Type[T]], Type[T]]:
        """类装饰器：将算子实现注册到指定激活槽位"""

        def _decorator(plugin_cls: Type[T]) -> Type[T]:
            bucket = cls._registry.setdefault(stage, {})
            bucket[name] = _ActivationPluginEntry(
                stage=stage, name=name, cls=plugin_cls, is_default=is_default
            )
            logger.debug(
                "[ActivationPluginRegistry] 注册插件: stage=%s, name=%s, cls=%s, is_default=%s",
                stage.value,
                name,
                plugin_cls.__name__,
                is_default,
            )
            return plugin_cls

        return _decorator

    @classmethod
    def discover(cls, package_name: str = PLUGINS_PACKAGE) -> None:
        """幂等扫描指定包下的所有子模块，自动触发 @register 装饰器"""
        if package_name in cls._discovered_packages:
            return
        pkg = importlib.import_module(package_name)
        pkg_paths = getattr(pkg, "__path__", None)
        if pkg_paths:
            for mod in pkgutil.iter_modules(pkg_paths):
                if not mod.name.startswith("_"):
                    importlib.import_module(f"{package_name}.{mod.name}")
        cls._discovered_packages.add(package_name)

    @classmethod
    def _instantiate(
        cls,
        entry: _ActivationPluginEntry,
        shared_deps: Optional[Dict[str, Any]] = None,
        init_kwargs: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """按 __init__ 参数签名，从 shared_deps 与显式 init_kwargs 自动按需注入依赖"""
        deps = shared_deps or {}
        explicit = init_kwargs or {}
        sig = inspect.signature(entry.cls.__init__)
        accepts_var_kwargs = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
        call_kwargs: Dict[str, Any] = {}
        if accepts_var_kwargs:
            call_kwargs.update(deps)
            call_kwargs.update(explicit)
        else:
            for param_name in sig.parameters:
                if param_name == "self":
                    continue
                if param_name in explicit:
                    call_kwargs[param_name] = explicit[param_name]
                elif param_name in deps:
                    call_kwargs[param_name] = deps[param_name]
        return entry.cls(**call_kwargs)

    @classmethod
    def resolve(
        cls,
        stage: ActivationStage,
        active_name: Optional[str] = None,
        shared_deps: Optional[Dict[str, Any]] = None,
        init_kwargs: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """解析并实例化指定槽位算子；名称缺失或未匹配时回退该槽位默认算子"""
        bucket = cls._registry.get(stage, {})
        if not bucket:
            raise LookupError(f"激活槽位 [{stage.value}] 未注册任何可用插件")
        if active_name and active_name in bucket:
            entry = bucket[active_name]
        elif active_name:
            entry = next((e for e in bucket.values() if e.is_default), None)
            if entry is None:
                raise LookupError(
                    f"激活槽位 [{stage.value}] 未找到插件 '{active_name}'，且无默认兜底插件"
                )
        else:
            entry = next((e for e in bucket.values() if e.is_default), None) or next(
                iter(bucket.values())
            )
        return cls._instantiate(entry, shared_deps=shared_deps, init_kwargs=init_kwargs)

    @classmethod
    def registered_names(cls, stage: ActivationStage) -> Set[str]:
        """返回指定槽位已注册的算子名集合"""
        return set(cls._registry.get(stage, {}))