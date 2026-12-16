# /infra/llm/strategies/gateway_400_retry.py
from __future__ import annotations

import logging
from typing import Any, Tuple

from openai import BadRequestError

from infra.llm.protocols import ModelRecoveryContext
from infra.llm.registry import ModelRecoveryRegistry

logger = logging.getLogger(__name__)


@ModelRecoveryRegistry.register("transient_gateway_400_retry")
class TransientGateway400RetryStrategy:
    """恢复策略 1：识别内网网关瞬态 400 JSON 截断抽风，主模型原地重发"""

    _MARKERS: Tuple[str, ...] = ("Unterminated string", "Expecting value", "Invalid JSON", "JSONDecodeError")

    def __init__(self, max_retries: int = 1) -> None:
        self._max_retries = max_retries

    @property
    def name(self) -> str:
        return "transient_gateway_400_retry"

    def can_handle(self, ctx: ModelRecoveryContext) -> bool:
        # 若前置降级策略（如分片生成、ToolCall 精简重发）已经介入过，不再退回全量原地重发
        if ctx.attempt > 0:
             return False
                    
        err = ctx.last_error
        target = err.__cause__ if err.__cause__ is not None else err
        is_400 = (
            isinstance(target, BadRequestError)
            or getattr(target, "status_code", None) == 400
            or "Error code: 400" in str(err)
        )
        return is_400 and any(m in str(err) for m in self._MARKERS)

    async def recover(self, ctx: ModelRecoveryContext) -> Any:
        last_err: BaseException = ctx.last_error
        for idx in range(1, self._max_retries + 1):
            logger.warning(
                "[Resilience:%s] 命中网关瞬态 400 JSON 抽风，执行第 %d/%d 次原地重发...",
                ctx.scene,
                idx,
                self._max_retries,
            )
            try:
                return await ctx.primary_call(ctx.messages, ctx.kwargs)
            except Exception as retry_err:
                last_err = retry_err
        raise last_err
