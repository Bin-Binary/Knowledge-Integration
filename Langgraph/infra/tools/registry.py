import importlib
import inspect
import logging
import pkgutil
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Protocol, Sequence, Type, Union, runtime_checkable

from langchain_core.tools import BaseTool
from protocols.integration import ToolRegistryProtocol

logger = logging.getLogger(__name__)


@runtime_checkable
class ToolProviderProtocol(Protocol):
    """单个工具提供者契约（同时兼容同步与异步 get_tools_for_agent）"""

    def get_tools_for_agent(
        self, agent_name: str
    ) -> Union[List[BaseTool], Awaitable[List[BaseTool]]]:
        ...


@dataclass(frozen=True)
class ToolProviderSpec:
    """工具提供者元数据规范"""

    provider_id: str
    provider_cls: Type[Any]
    priority: int = 100  # 数值越小优先级越高，高优先级工具覆盖低优先级同名工具
    agents: Optional[tuple[str, ...]] = None  # None 表示不限制，交由 Provider 内部自行过滤
    enabled: bool = True

DEFAULT_TOOL_PACKAGES: tuple[str, ...] = (
    "infra.tools",
    "infra.skills",
    "infra.mcp",
)

class ToolProviderCatalog:
    """全局工具提供者自发现目录"""

    _specs: Dict[str, ToolProviderSpec] = {}
    _discovered_packages: set[str] = set()

    @classmethod
    def register_provider(
        cls,
        provider_id: str,
        priority: int = 100,
        agents: Optional[Sequence[str]] = None,
        enabled: bool = True,
    ) -> Callable[[Type[Any]], Type[Any]]:
        """装饰器：将 ToolProvider 类自注册到全局目录"""

        def decorator(provider_cls: Type[Any]) -> Type[Any]:
            if provider_id in cls._specs:
                raise ValueError(f"Duplicate tool provider_id registered: '{provider_id}'")
            cls._specs[provider_id] = ToolProviderSpec(
                provider_id=provider_id,
                provider_cls=provider_cls,
                priority=priority,
                agents=tuple(agents) if agents is not None else None,
                enabled=enabled,
            )
            return provider_cls

        return decorator

    @classmethod
    def discover(cls, packages: Sequence[str] = DEFAULT_TOOL_PACKAGES) -> None:
        """递归自动扫描并导入指定包及其所有子包下的模块，触发装饰器注册"""
        for package_name in packages:
            if package_name in cls._discovered_packages:
                continue
            package = importlib.import_module(package_name)
            if hasattr(package, "__path__"):
                for _, module_name, _ in pkgutil.walk_packages(
                    package.__path__, prefix=f"{package_name}."
                ):
                    rel_parts = module_name[len(package_name) + 1 :].split(".")
                    if any(part.startswith("_") for part in rel_parts):
                        continue
                    importlib.import_module(module_name)
            cls._discovered_packages.add(package_name)

    @classmethod
    def get_specs(cls) -> List[ToolProviderSpec]:
        """按 priority 升序返回所有启用的 Provider 规范"""
        return sorted(
            (spec for spec in cls._specs.values() if spec.enabled),
            key=lambda s: s.priority,
        )

    @classmethod
    def reset(cls) -> None:
        """重置目录状态（仅供单元测试隔离使用）"""
        cls._specs.clear()
        cls._discovered_packages.clear()


class AggregatedToolRegistry(ToolRegistryProtocol):
    """
    聚合工具注册器（实现 protocols.integration.ToolRegistryProtocol）：
    1. 自动扫描包并基于 inspect.signature 按需注入依赖；
    2. 统一调度同步/异步 ToolProvider；
    3. 按 priority 优先级执行同名 BaseTool 去重覆盖。
    """

    def __init__(self, providers: List[tuple[ToolProviderSpec, ToolProviderProtocol]]) -> None:
        self._providers = providers

    @classmethod
    def build_from_catalog(
        cls,
        packages: Sequence[str] = DEFAULT_TOOL_PACKAGES,
        **available_dependencies: Any,
    ) -> "AggregatedToolRegistry":
        """自动发现插件，根据 __init__ 签名匹配注入依赖并实例化"""
        ToolProviderCatalog.discover(packages)
        instantiated: List[tuple[ToolProviderSpec, ToolProviderProtocol]] = []

        for spec in ToolProviderCatalog.get_specs():
            sig = inspect.signature(spec.provider_cls.__init__)
            init_kwargs: Dict[str, Any] = {}

            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                if param_name in available_dependencies:
                    init_kwargs[param_name] = available_dependencies[param_name]
                elif param.default is inspect.Parameter.empty and param.kind not in (
                    inspect.Parameter.VAR_POSITIONAL,
                    inspect.Parameter.VAR_KEYWORD,
                ):
                    raise RuntimeError(
                        f"Missing required dependency '{param_name}' for ToolProvider '{spec.provider_id}'"
                    )

            instance = spec.provider_cls(**init_kwargs)
            instantiated.append((spec, instance))
            logger.debug("Registered ToolProvider '%s' (priority=%d)", spec.provider_id, spec.priority)

        return cls(instantiated)

    async def get_tools_for_agent(self, agent_name: str) -> list[BaseTool]:
        """实现 ToolRegistryProtocol：异步聚合指定 Agent 的全部可用工具并按优先级去重"""
        deduped_tools: Dict[str, BaseTool] = {}

        for spec, provider in self._providers:
            if spec.agents is not None and agent_name not in spec.agents:
                continue

            result = provider.get_tools_for_agent(agent_name)
            tools = await result if inspect.isawaitable(result) else result

            for tool in tools:
                if tool.name not in deduped_tools:
                    deduped_tools[tool.name] = tool
                else:
                    logger.debug(
                        "Tool '%s' from provider '%s' shadowed by higher-priority provider",
                        tool.name,
                        spec.provider_id,
                    )

        return list(deduped_tools.values())
