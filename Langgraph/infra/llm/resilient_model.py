# infra/llm/resilient_model.py
from __future__ import annotations

import logging
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional, Tuple, TypeVar

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable, RunnableConfig
from pydantic import Field

from infra.llm.protocols import (
    InputSanitizerProtocol,
    ModelRecoveryContext,
    ModelRecoveryStrategyProtocol,
    OutputPostProcessorProtocol,
)
from infra.llm.registry import ModelRecoveryRegistry
from infra.llm.strategies import L1StructuredJsonHealer, Utf8ControlCharSanitizer

logger = logging.getLogger(__name__)
T = TypeVar("T")


async def _execute_pipeline(
    messages: Any,
    kwargs: Dict[str, Any],
    primary_fn: Callable[[Any, Dict[str, Any]], Awaitable[T]],
    backup_fn: Optional[Callable[[Any, Dict[str, Any]], Awaitable[T]]],
    strategies: Tuple[ModelRecoveryStrategyProtocol, ...],
    scene: str,
    *,
    schema: Optional[Any] = None,
    primary_model: Optional[BaseChatModel] = None,
    structured_kwargs: Optional[Dict[str, Any]] = None,
) -> T:
    """按注册顺序执行可拔插恢复策略管线（支持载荷改写接力）"""
    try:
        return await primary_fn(messages, kwargs)
    except Exception as initial_err:
        ctx = ModelRecoveryContext(
            scene=scene,
            last_error=initial_err,
            messages=messages,
            kwargs=dict(kwargs),
            primary_call=primary_fn,
            backup_call=backup_fn,
            schema=schema,
            primary_model=primary_model,
            structured_kwargs=structured_kwargs,
        )
        for strategy in strategies:
            if not strategy.can_handle(ctx):
                continue
            try:
                return await strategy.recover(ctx)
            except Exception as next_err:
                ctx.last_error = next_err
                ctx.attempt += 1
        if ctx.last_error is not initial_err:
            raise ctx.last_error from initial_err
        raise initial_err


class _ResilientRunnable(Runnable[Any, T]):
    """将 bind_tools / with_structured_output 返回的 Runnable 纳入可拔插策略管线"""

    def __init__(
        self,
        primary: Runnable[Any, T],
        backup: Optional[Runnable[Any, T]],
        sanitizers: Tuple[InputSanitizerProtocol, ...],
        strategies: Tuple[ModelRecoveryStrategyProtocol, ...],
        scene: str,
        *,
        schema: Optional[Any] = None,
        primary_model: Optional[BaseChatModel] = None,
        structured_kwargs: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._primary = primary
        self._backup = backup
        self._sanitizers = sanitizers
        self._strategies = strategies
        self._scene = scene
        self._schema = schema
        self._primary_model = primary_model
        self._structured_kwargs = structured_kwargs

    def _clean(self, data: Any) -> Any:
        for s in self._sanitizers:
            data = s.sanitize(data)
        return data

    def invoke(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any) -> T:
        return self._primary.invoke(self._clean(input), config=config, **kwargs)

    async def ainvoke(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any) -> T:
        safe_in = self._clean(input)
        return await _execute_pipeline(
            messages=safe_in,
            kwargs=kwargs,
            primary_fn=lambda m, kw: self._primary.ainvoke(m, config=config, **kw),
            backup_fn=(lambda m, kw: self._backup.ainvoke(m, config=config, **kw)) if self._backup else None,
            strategies=self._strategies,
            scene=self._scene,
            schema=self._schema,
            primary_model=self._primary_model,
            structured_kwargs=self._structured_kwargs,
        )


class ResilientChatModel(BaseChatModel):
    """对外完全透明的三段式可拔插高可用模型底座"""

    primary: BaseChatModel
    backup: Optional[BaseChatModel] = None
    input_sanitizers: Tuple[InputSanitizerProtocol, ...] = Field(
        default_factory=lambda: (Utf8ControlCharSanitizer(),)
    )
    output_processors: Tuple[OutputPostProcessorProtocol, ...] = Field(
        default_factory=lambda: (L1StructuredJsonHealer(),)
    )
    recovery_strategies: Tuple[ModelRecoveryStrategyProtocol, ...] = Field(
        default_factory=ModelRecoveryRegistry.build_pipeline
    )

    @property
    def _llm_type(self) -> str:
        return f"resilient_{self.primary._llm_type}"

    def _clean_messages(self, messages: List[BaseMessage]) -> List[BaseMessage]:
        res: Any = messages
        for s in self.input_sanitizers:
            res = s.sanitize(res)
        return res

    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable[Any, Any]:
        return _ResilientRunnable(
            primary=self.primary.bind_tools(tools, **kwargs),
            backup=self.backup.bind_tools(tools, **kwargs) if self.backup else None,
            sanitizers=self.input_sanitizers,
            strategies=self.recovery_strategies,
            scene="bind_tools",
            primary_model=self.primary,
        )

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Runnable[Any, Any]:
        want_raw = kwargs.get("include_raw", False)
        inner_kw = {**kwargs, "include_raw": True}

        def _build(model: BaseChatModel) -> Runnable[Any, Any]:
            chain: Any = model.with_structured_output(schema, **inner_kw)
            for proc in self.output_processors:
                chain = proc.wrap_structured_chain(chain, schema, include_raw=want_raw)
            return chain

        return _ResilientRunnable(
            primary=_build(self.primary),
            backup=_build(self.backup) if self.backup else None,
            sanitizers=self.input_sanitizers,
            strategies=self.recovery_strategies,
            scene="structured_output",
            schema=schema,
            primary_model=self.primary,
            structured_kwargs=kwargs,
        )

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self.primary._generate(self._clean_messages(messages), stop=stop, run_manager=run_manager, **kwargs)

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        safe_msgs = self._clean_messages(messages)
        return await _execute_pipeline(
            messages=safe_msgs,
            kwargs=kwargs,
            primary_fn=lambda m, kw: self.primary._agenerate(m, stop=stop, run_manager=run_manager, **kw),
            backup_fn=(lambda m, kw: self.backup._agenerate(m, stop=stop, run_manager=run_manager, **kw)) if self.backup else None,
            strategies=self.recovery_strategies,
            scene="chat",
        )

    async def _astream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        safe_msgs = self._clean_messages(messages)
        has_yielded = False
        try:
            async for chunk in self.primary._astream(safe_msgs, stop=stop, run_manager=run_manager, **kwargs):
                has_yielded = True
                yield chunk
        except Exception as err:
            if self.backup is None or has_yielded:
                raise
            logger.warning("[Resilience:stream] 首 Token 前失败 (%s)，切换备用模型流式容灾...", type(err).__name__)
            async for chunk in self.backup._astream(safe_msgs, stop=stop, run_manager=run_manager, **kwargs):
                yield chunk
