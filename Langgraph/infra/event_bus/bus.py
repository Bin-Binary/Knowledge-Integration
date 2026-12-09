# /infra/event_bus/bus.py
from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import pkgutil
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Type

from infra.event_bus.schemas import BaseBusEvent

logger = logging.getLogger(__name__)

EventHandler = Callable[..., Awaitable[None]]
BusInterceptor = Callable[[BaseBusEvent], Optional[str]]  # 返回非空字符串表示拦截丢弃原因


@dataclass(frozen=True)
class EventSubscriptionSpec:
    subscriber_id: str
    event_cls: Type[BaseBusEvent]
    handler: EventHandler
    priority: int = 50
    enabled: bool = True


class EventBusCatalog:
    """异步事件总线全局订阅者自发现目录（对齐 ToolProviderCatalog 设计）"""

    _SUBSCRIPTIONS: Dict[str, EventSubscriptionSpec] = {}
    _discovered_packages: set[str] = set()

    @classmethod
    def subscribe(
        cls,
        event_cls: Type[BaseBusEvent],
        *,
        subscriber_id: Optional[str] = None,
        priority: int = 50,
        enabled: bool = True,
    ) -> Callable[[EventHandler], EventHandler]:
        """装饰器：将异步处理函数注册为指定事件类型的订阅者"""

        def _decorator(fn: EventHandler) -> EventHandler:
            sid = subscriber_id or f"{fn.__module__}.{fn.__qualname__}"
            cls._SUBSCRIPTIONS[sid] = EventSubscriptionSpec(
                subscriber_id=sid,
                event_cls=event_cls,
                handler=fn,
                priority=priority,
                enabled=enabled,
            )
            return fn

        return _decorator

    @classmethod
    def discover(cls, packages: Sequence[str]) -> None:
        """自动递归扫描指定包路径，触发 @EventBusCatalog.subscribe 装饰器"""
        for pkg_name in packages:
            if pkg_name in cls._discovered_packages:
                continue
            try:
                pkg = importlib.import_module(pkg_name)
            except ModuleNotFoundError as exc:
                logger.warning("[EventBusCatalog] 跳过不存在的订阅包 '%s': %s", pkg_name, exc)
                continue

            pkg_path = getattr(pkg, "__path__", None)
            if pkg_path:
                for _, mod_name, _ in pkgutil.walk_packages(pkg_path, prefix=f"{pkg_name}."):
                    if not mod_name.rsplit(".", 1)[-1].startswith("_"):
                        importlib.import_module(mod_name)
            cls._discovered_packages.add(pkg_name)

    @classmethod
    def get_specs_for(cls, event_cls: Type[BaseBusEvent]) -> List[EventSubscriptionSpec]:
        matched = [
            spec
            for spec in cls._SUBSCRIPTIONS.values()
            if spec.enabled and issubclass(event_cls, spec.event_cls)
        ]
        return sorted(matched, key=lambda s: s.priority)


class AsyncEventBus:
    """
    轻量级内存异步事件总线（支持依赖自动注入、异常隔离与横切拦截护栏）
    """

    def __init__(
        self,
        *,
        shared_deps: Optional[Dict[str, Any]] = None,
        interceptors: Optional[Sequence[BusInterceptor]] = None,
        max_payload_bytes: int = 16384,
    ) -> None:
        self._deps = dict(shared_deps or {})
        self._interceptors: List[BusInterceptor] = list(interceptors or [])
        self._max_payload_bytes = max_payload_bytes

    def update_dependencies(self, deps: Dict[str, Any]) -> None:
        """支持容器分阶段装配后动态补充依赖（如 runtime_memory / dispatcher）"""
        self._deps.update(deps)

    def add_interceptor(self, interceptor: BusInterceptor) -> None:
        self._interceptors.append(interceptor)

    async def publish(self, event: BaseBusEvent) -> int:
        """发布强类型事件：先经拦截器护栏，再按 priority 并发派发给匹配订阅者"""
        size = event.payload_bytes()
        if size > self._max_payload_bytes:
            logger.warning(
                "[AsyncEventBus] 事件 '%s' 载荷过大 (%dB > %dB)，请检查是否违反 Pass-by-Reference 原则！",
                event.event_name,
                size,
                self._max_payload_bytes,
            )

        for interceptor in self._interceptors:
            reject_reason = interceptor(event)
            if reject_reason:
                logger.debug(
                    "[AsyncEventBus] 拦截丢弃事件 '%s' (id=%s): %s",
                    event.event_name,
                    event.event_id,
                    reject_reason,
                )
                return 0

        specs = EventBusCatalog.get_specs_for(type(event))
        if not specs:
            return 0

        async def _invoke(spec: EventSubscriptionSpec) -> None:
            try:
                sig = inspect.signature(spec.handler)
                kwargs: Dict[str, Any] = {}
                params = list(sig.parameters.values())
                for idx, param in enumerate(params):
                    p_name = param.name
                    if p_name in ("event", "evt") or (
                        idx == 0 and p_name != "bus" and p_name not in self._deps
                    ):
                        kwargs[p_name] = event
                    elif p_name == "bus":
                        kwargs[p_name] = self
                    elif p_name in self._deps:
                        kwargs[p_name] = self._deps[p_name]
                await spec.handler(**kwargs)
            except Exception as exc:
                logger.warning(
                    "[AsyncEventBus] 订阅者 '%s' 处理事件 '%s' 异常: %s",
                    spec.subscriber_id,
                    event.event_name,
                    exc,
                )

        await asyncio.gather(*(_invoke(s) for s in specs))
        return len(specs)
