# /infra/llm/strategies/tool_call_chunking_nudge.py
from __future__ import annotations

import logging
from typing import Any

from infra.llm.protocols import ModelRecoveryContext
from infra.llm.registry import ModelRecoveryRegistry
from infra.llm.strategies._truncation_utils import (
    append_instruction_to_messages,
    is_truncation_error,
)

logger = logging.getLogger(__name__)


@ModelRecoveryRegistry.register("tool_call_chunking_nudge")
class ToolCallChunkingNudgeStrategy:
    """恢复策略：针对子代理 bind_tools 单轮并发输出过多长参数触发网关 400 截断时，自动注入分批提示重发"""

    def __init__(self, max_recommended_calls: int = 3) -> None:
        self._max_recommended_calls = max_recommended_calls

    @property
    def name(self) -> str:
        return "tool_call_chunking_nudge"

    def can_handle(self, ctx: ModelRecoveryContext) -> bool:
        return ctx.scene == "bind_tools" and is_truncation_error(ctx.last_error)

    async def recover(self, ctx: ModelRecoveryContext) -> Any:
        logger.warning(
            "[Resilience:%s] 检测到单轮 ToolCall 参数超长触发 400 截断，注入分批输出指令重发...",
            ctx.scene,
        )
        nudge = (
            "[SYSTEM RECOVERY] 上一次响应因单轮生成的工具调用参数总长度超出 max_tokens 上限，被网关截断报错。"
            f"请立即缩小单轮输出体积：**本轮最多并发调用 {self._max_recommended_calls} 个工具**（或精简单次写入内容），分多轮逐步完成剩余工作！"
        )
        patched_messages = append_instruction_to_messages(ctx.messages, nudge)
        return await ctx.primary_call(patched_messages, ctx.kwargs)
