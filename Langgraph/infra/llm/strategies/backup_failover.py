# /infra/llm/strategies/backup_failover.py
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Tuple

import httpx
from langchain_core.exceptions import OutputParserException
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    BadRequestError,
    InternalServerError,
    LengthFinishReasonError,
    RateLimitError,
)
from pydantic import ValidationError

from infra.exceptions import ModelServiceUnavailableError, StructuredOutputError
from infra.llm.protocols import ModelRecoveryContext
from infra.llm.registry import ModelRecoveryRegistry

logger = logging.getLogger(__name__)

DEFAULT_FAILOVER_EXCEPTIONS: Tuple[type[BaseException], ...] = (
    RateLimitError,
    APITimeoutError,
    InternalServerError,
    APIConnectionError,
    APIStatusError,
    LengthFinishReasonError,
    httpx.TimeoutException,
    httpx.ConnectError,
    asyncio.TimeoutError,
    TimeoutError,
    StructuredOutputError,
    ModelServiceUnavailableError,
    OutputParserException,
    ValidationError,
    json.JSONDecodeError,
)


@ModelRecoveryRegistry.register("backup_model_failover")
class BackupModelFailoverStrategy:
    """恢复策略 2：主模型不可用时无缝切换至异构备用模型容灾"""

    def __init__(
        self, failover_exceptions: Tuple[type[BaseException], ...] = DEFAULT_FAILOVER_EXCEPTIONS
    ) -> None:
        self._exceptions = (*failover_exceptions, BadRequestError)

    @property
    def name(self) -> str:
        return "backup_model_failover"

    def can_handle(self, ctx: ModelRecoveryContext) -> bool:
        return ctx.backup_call is not None and isinstance(ctx.last_error, self._exceptions)

    async def recover(self, ctx: ModelRecoveryContext) -> Any:
        assert ctx.backup_call is not None
        logger.warning(
            "[Resilience:%s] 主模型不可用 (%s)，切换备用模型容灾...",
            ctx.scene,
            type(ctx.last_error).__name__,
        )
        return await ctx.backup_call(ctx.messages, ctx.kwargs)
