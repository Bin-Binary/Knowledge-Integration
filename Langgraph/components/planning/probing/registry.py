# components/planning/probing/registry.py
from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Sequence, Type

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProbeProviderSpec:
    provider_id: str
    provider_cls: Type[Any]
    priority: int = 50


class GovernorProbeRegistry:
    """规划统筹者探测能力自发现注册表（横向扩展新探测域，纵向聚合前置上下文与只读探测工具）"""

    _PROVIDERS: Dict[str, ProbeProviderSpec] = {}
    _discovered: bool = False

    @classmethod
    def register(
        cls,
        provider_id: str,
        *,
        priority: int = 50,
    ) -> Callable[[Type[Any]], Type[Any]]:
        def _decorator(provider_cls: Type[Any]) -> Type[Any]:
            cls._PROVIDERS[provider_id] = ProbeProviderSpec(
                provider_id=provider_id,
                provider_cls=provider_cls,
                priority=priority,
            )
            return provider_cls

        return _decorator

    @classmethod
    def discover(cls, package_name: str = "components.planning.probing") -> None:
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
            logger.warning("[GovernorProbeRegistry] 扫描探测包失败 '%s': %s", package_name, exc)
        cls._discovered = True

    @classmethod
    def _instantiate_providers(cls, **available_deps: Any) -> List[Any]:
        cls.discover()
        instances: List[Any] = []
        ordered = sorted(cls._PROVIDERS.values(), key=lambda s: s.priority)
        for spec in ordered:
            sig = inspect.signature(spec.provider_cls.__init__)
            init_kwargs = {
                k: v
                for k, v in available_deps.items()
                if k in sig.parameters and k != "self"
            }
            instances.append(spec.provider_cls(**init_kwargs))
        return instances

    @classmethod
    def build_tools(cls, **available_deps: Any) -> List[BaseTool]:
        tools: List[BaseTool] = []
        for provider in cls._instantiate_providers(**available_deps):
            if hasattr(provider, "get_tools"):
                built: Sequence[BaseTool] = provider.get_tools()
                tools.extend(built)
        return tools

    @classmethod
    async def gather_initial_context(
        cls,
        *,
        session_id: str,
        user_goal: str,
        **available_deps: Any,
    ) -> str:
        blocks: List[str] = []
        for provider in cls._instantiate_providers(**available_deps):
            if hasattr(provider, "gather_initial_context"):
                block = await provider.gather_initial_context(
                    session_id=session_id,
                    user_goal=user_goal,
                )
                if block and str(block).strip():
                    blocks.append(str(block).strip())
        return "\n\n".join(blocks)
