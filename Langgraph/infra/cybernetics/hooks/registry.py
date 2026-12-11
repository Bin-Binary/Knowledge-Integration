# infra/cybernetics/hooks/registry.py
from __future__ import annotations

import importlib
import pkgutil
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Sequence


@dataclass
class CyberneticCallContext:
    """单次治理拦截帧上下文"""

    func_name: str
    args: tuple[Any, ...]
    kwargs: Dict[str, Any]
    control_meta: Dict[str, Any] = field(default_factory=dict)
    start_time: float = field(default_factory=time.time)
    short_circuit: bool = False
    short_circuit_value: Any = None


class CyberneticHook:
    """控制论切面插件基类"""

    def before_call(self, ctx: CyberneticCallContext) -> None:
        pass

    def after_call(self, ctx: CyberneticCallContext, result: Any) -> Any:
        return result

    def on_error(self, ctx: CyberneticCallContext, exc: Exception) -> None:
        raise exc


class CyberneticHookRegistry:
    """控制论切面自发现注册中心（横向新增切面只需在 hooks/ 下新建模块并装饰 @register）"""

    _HOOKS: Dict[str, Callable[..., CyberneticHook]] = {}
    _discovered: bool = False

    @classmethod
    def register(cls, hook_id: str) -> Callable[[Callable[..., CyberneticHook]], Callable[..., CyberneticHook]]:
        def _decorator(factory: Callable[..., CyberneticHook]) -> Callable[..., CyberneticHook]:
            cls._HOOKS[hook_id] = factory
            return factory

        return _decorator

    @classmethod
    def discover(cls, package_name: str = "infra.cybernetics.hooks") -> None:
        if cls._discovered:
            return
        pkg = importlib.import_module(package_name)
        for _, mod_name, _ in pkgutil.iter_modules(pkg.__path__, prefix=f"{package_name}."):
            if not mod_name.rsplit(".", 1)[-1].startswith("_"):
                importlib.import_module(mod_name)
        cls._discovered = True

    @classmethod
    def build_pipeline(
        cls,
        hook_ids: Sequence[str],
        options: Optional[Dict[str, Any]] = None,
    ) -> list[CyberneticHook]:
        cls.discover()
        opts = options or {}
        return [
            cls._HOOKS[hid](**opts.get(hid, {}))
            if hid in cls._HOOKS
            else (_ for _ in ()).throw(KeyError(f"未注册的控制论切面: '{hid}'"))
            for hid in hook_ids
        ]
