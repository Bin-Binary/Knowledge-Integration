# /infra/llm/protocols.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Type, Awaitable, Callable, Dict, Optional, Protocol, runtime_checkable


@dataclass
class ModelRecoveryContext:
    """单次模型调用失败时的可变恢复上下文（支持原样重试或动态改写 messages/kwargs 后重发）"""

    scene: str
    last_error: BaseException
    messages: Any
    kwargs: Dict[str, Any]
    primary_call: Callable[[Any, Dict[str, Any]], Awaitable[Any]]
    backup_call: Optional[Callable[[Any, Dict[str, Any]], Awaitable[Any]]] = None
    attempt: int = 0
    # 新增：供结构化分片降级策略动态构建子 Schema Chain
    schema: Optional[Type[Any]] = None
    primary_model: Optional[Any] = None
    structured_kwargs: Optional[Dict[str, Any]] = None

@runtime_checkable
class InputSanitizerProtocol(Protocol):
    """[阶段 1] 输入前置清洗插件协议"""

    def sanitize(self, messages: Any) -> Any: ...


@runtime_checkable
class OutputPostProcessorProtocol(Protocol):
    """[阶段 2] 输出后置解析/自愈插件协议（如结构化输出 L1 格式清洗）"""

    def wrap_structured_chain(
        self, chain: Any, schema: Any, *, include_raw: bool = False
    ) -> Any: ...


@runtime_checkable
class ModelRecoveryStrategyProtocol(Protocol):
    """[阶段 3] 模型驱动级异常恢复策略插件协议"""

    @property
    def name(self) -> str: ...

    def can_handle(self, ctx: ModelRecoveryContext) -> bool: ...

    async def recover(self, ctx: ModelRecoveryContext) -> Any: ...
