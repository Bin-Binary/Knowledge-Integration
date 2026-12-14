# /infra/checkpoint/registry.py
"""检查点后端注册中心（D3）：按配置键自发现，新增后端不改动装配代码。

契约（依赖倒置）：本层只认识"打开器"这一抽象，不认识任何具体配置模型；
配置方通过 `opener_params()` 提供候选参数，打开器按自身签名自适应取用。
"""
from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any, Callable, Dict, Mapping, Protocol, runtime_checkable

from langgraph.checkpoint.base import BaseCheckpointSaver

from infra.param_binding import bind_kwargs

CheckpointerOpener = Callable[..., AbstractAsyncContextManager[BaseCheckpointSaver[Any]]]


@runtime_checkable
class CheckpointConfigProtocol(Protocol):
    """检查点配置最小契约：后端类型键 + 候选参数集合"""

    backend: str

    def opener_params(self) -> Mapping[str, Any]:
        ...


class CheckpointBackendRegistry:
    """检查点后端声明式注册中心"""

    _OPENERS: Dict[str, CheckpointerOpener] = {}

    @classmethod
    def register(cls, kind: str) -> Callable[[CheckpointerOpener], CheckpointerOpener]:
        def _decorator(opener: CheckpointerOpener) -> CheckpointerOpener:
            cls._OPENERS[kind] = opener
            return opener

        return _decorator

    @classmethod
    def registered_kinds(cls) -> list[str]:
        return sorted(cls._OPENERS.keys())

    @classmethod
    def open(cls, kind: str, **params: Any) -> AbstractAsyncContextManager[BaseCheckpointSaver[Any]]:
        """按后端键打开检查点上下文；多余参数按打开器签名自动裁剪"""
        opener = cls._OPENERS.get(kind)
        if opener is None:
            raise KeyError(
                f"未注册的检查点后端: '{kind}'，已注册: {cls.registered_kinds()}"
            )
        return opener(**bind_kwargs(opener, params))

    @classmethod
    def open_for(
        cls, config: CheckpointConfigProtocol
    ) -> AbstractAsyncContextManager[BaseCheckpointSaver[Any]]:
        """按配置对象打开检查点上下文（装配层唯一入口）"""
        return cls.open(str(config.backend), **dict(config.opener_params()))


__all__ = ["CheckpointBackendRegistry", "CheckpointConfigProtocol", "CheckpointerOpener"]
