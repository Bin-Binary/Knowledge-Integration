# infra/deepagent/middlewares/bridge.py
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, Optional

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime

from infra.exceptions import AgentBusinessError, ProcessCulminationRelaySignal
from infra.observability import get_current_trace_id
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from schemas.recovery import FailureContext


class DeepAgentExecutionError(AgentBusinessError):
    """DeepAgent 单体运行时标准化异常载体（携带不可变 FailureContext）"""

    def __init__(self, failure_context: FailureContext) -> None:
        self.failure_context = failure_context
        hint = failure_context.metadata.get("user_friendly_hint")
        super().__init__(
            message=failure_context.error_message,
            error_code=failure_context.category,
            raw_output=failure_context.raw_output,
            user_friendly_hint=str(hint) if hint else None,
            metadata=dict(failure_context.metadata),
        )


def map_deepagent_exception(
    exc: Exception,
    *,
    mapper: RegistryExceptionMapper,
    worker_name: str,
    user_query: Optional[str] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> DeepAgentExecutionError:
    if isinstance(exc, DeepAgentExecutionError):
        return exc

    failure_ctx = mapper(
        exc,
        trace_id=get_current_trace_id(),
        failed_stage=worker_name,
        user_query=user_query,
        extra_metadata=extra_metadata,
    )
    return DeepAgentExecutionError(failure_ctx)


class DeepAgentGuardMiddleware(AgentMiddleware):
    """
    DeepAgents 极简安全与异常边界中间件：
    1. abefore_agent: 清洗进入 Worker 的最新用户消息；
    2. awrap_model_call & awrap_tool_call: 统一异常边界（放行 GraphInterrupt、ProcessCulminationRelaySignal，其余经 RegistryExceptionMapper 标准化）。
    """

    def __init__(
        self,
        *,
        worker_name: str,
        sanitizer: Optional[InputSanitizationPipeline] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._sanitizer = sanitizer or InputSanitizationPipeline()
        self._exception_mapper = exception_mapper

    async def abefore_agent(
        self,
        state: AgentState,
        runtime: Runtime[Any],
    ) -> Optional[Dict[str, Any]]:
        _ = runtime
        messages = state.get("messages") or []
        if not messages:
            return None

        last_msg = messages[-1]
        if isinstance(last_msg, HumanMessage) and isinstance(last_msg.content, str):
            cleaned = await self._sanitizer.asanitize(last_msg.content)
            if cleaned != last_msg.content:
                updated_messages = list(messages)
                updated_messages[-1] = HumanMessage(
                    content=cleaned,
                    id=last_msg.id,
                    name=last_msg.name,
                    additional_kwargs=dict(last_msg.additional_kwargs),
                )
                return {"messages": updated_messages}
        return None

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        try:
            return await handler(request)
        except Exception as exc:
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt") or isinstance(
                exc, ProcessCulminationRelaySignal
            ):
                raise
            self._raise_mapped_if_configured(exc)
            raise


    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[Any]],
    ) -> Any:
        try:
            return await handler(request)
        except Exception as exc:
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt") or isinstance(
                exc, ProcessCulminationRelaySignal
            ):
                raise
            tool_name = str((request.tool_call or {}).get("name", "unknown_tool"))
            if isinstance(exc, UnicodeError):
                tc_id = str((request.tool_call or {}).get("id", ""))
                return ToolMessage(
                    content=(
                        f"[TOOL_ERROR] 工具 `{tool_name}` 遇到文件编码解码异常 ({exc})，"
                        "请缩小检索范围（指定具体子目录 `path` 或 `glob` 参数）后重试。"
                    ),
                    tool_call_id=tc_id,
                    name=tool_name,
                )
            self._raise_mapped_if_configured(exc, extra_metadata={"tool_name": tool_name})
            raise

    def _raise_mapped_if_configured(
        self,
        exc: Exception,
        *,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        if self._exception_mapper is None:
            return
        mapped = map_deepagent_exception(
            exc,
            mapper=self._exception_mapper,
            worker_name=self._worker_name,
            extra_metadata=extra_metadata,
        )
        if mapped is exc:
            raise exc
        raise mapped from exc
