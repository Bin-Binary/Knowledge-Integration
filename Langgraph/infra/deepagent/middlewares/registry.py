# /infra/deepagent/middlewares/registry.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence

from langchain.agents.middleware import AgentMiddleware

from infra.deepagent.spec import DeepWorkerSpec
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline

DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER: tuple[str, ...] = (
    "guard",
    "telemetry",
    "context_window",
    "tool_sanitizer",
    "read_cache",
)


@dataclass(frozen=True)
class MiddlewareBuildContext:
    """DeepAgent 中间件构建不可变上下文"""

    scoped_name: str
    spec: DeepWorkerSpec
    effective_ws: Optional[str] = None
    sanitizer: Optional[InputSanitizationPipeline] = None
    exception_mapper: Optional[RegistryExceptionMapper] = None
    max_rounds: Optional[int] = None


MiddlewareBuilder = Callable[[MiddlewareBuildContext], Optional[AgentMiddleware]]


class DeepAgentMiddlewareRegistry:
    """DeepAgent 运行期洋葱中间件声明式注册中心"""

    _BUILDERS: Dict[str, MiddlewareBuilder] = {}

    @classmethod
    def register(cls, name: str) -> Callable[[MiddlewareBuilder], MiddlewareBuilder]:
        def _decorator(fn: MiddlewareBuilder) -> MiddlewareBuilder:
            cls._BUILDERS[name] = fn
            return fn

        return _decorator

    @classmethod
    def build_pipeline(
        cls,
        ctx: MiddlewareBuildContext,
        order: Sequence[str] = DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER,
    ) -> List[AgentMiddleware]:
        middlewares: List[AgentMiddleware] = []
        for name in order:
            builder = cls._BUILDERS.get(name)
            if builder is None:
                raise KeyError(
                    f"未注册的 DeepAgent 中间件: '{name}'，已注册: {list(cls._BUILDERS.keys())}"
                )
            if (mw := builder(ctx)) is not None:
                middlewares.append(mw)
        return middlewares