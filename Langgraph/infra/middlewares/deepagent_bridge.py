# infra/middlewares/deepagent_bridge.py
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict, Optional, Sequence, Tuple, Type

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime

from infra.exceptions import AgentBusinessError
from infra.middlewares.model_failover import DEFAULT_FAILOVER_EXCEPTIONS
from infra.observability import emit_component_status, get_current_trace_id
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from schemas.recovery import FailureContext

logger = logging.getLogger(__name__)


class DeepAgentExecutionError(AgentBusinessError):
    """
    DeepAgent 单体运行时标准化异常载体：
    - 继承 AgentBusinessError（天然满足 ClassifiableErrorProtocol）；
    - 内部携带由 RegistryExceptionMapper 生成的不可变 FailureContext，
      确保主图 recovery_node 责任链可直接提取诊断元数据与用户友好提示。
    """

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
    """
    统一将 DeepAgent 运行期未捕获异常转换为 DeepAgentExecutionError：
    精确对齐 RegistryExceptionMapper.__call__(exc, trace_id=..., failed_stage=...) 签名。
    """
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
    DeepAgents 护城河全链路桥接中间件（实现 AgentMiddleware 协议）：
    1. abefore_agent: 调用 InputSanitizationPipeline 清洗进入 Worker 的最新用户消息；
    2. awrap_model_call: 在主模型触发瞬态/解析异常时无缝切换至 backup_model 重试；
    3. awrap_tool_call: 通过 emit_component_status 将内部工具执行进度实时推送至 SSE 遥测队列；
    4. 异常拦截边界: 捕获执行期异常并经 RegistryExceptionMapper 标准化为 FailureContext。
    """

    def __init__(
        self,
        *,
        worker_name: str,
        backup_model: Optional[BaseChatModel] = None,
        sanitizer: Optional[InputSanitizationPipeline] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        failover_exceptions: Tuple[Type[BaseException], ...] = DEFAULT_FAILOVER_EXCEPTIONS,
        emit_telemetry: bool = True,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._backup_model = backup_model
        self._sanitizer = sanitizer or InputSanitizationPipeline()
        self._exception_mapper = exception_mapper
        self._failover_exceptions = failover_exceptions
        self._emit_telemetry = emit_telemetry

    async def abefore_agent(
        self,
        state: AgentState,
        runtime: Runtime[Any],
    ) -> Optional[Dict[str, Any]]:
        """前置输入消毒：清洗进入 DeepAgent 状态图的最新一条用户文本消息"""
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
        """模型级主备透明容灾：主模型失败时自动切换 backup_model 重试"""
        try:
            return await handler(request)
        except self._failover_exceptions as primary_err:
            if self._backup_model is None:
                self._raise_mapped_if_configured(primary_err)
                raise

            logger.warning(
                "[DeepAgentGuard:%s] Primary model failed (%s: %s), failing over to backup model...",
                self._worker_name,
                type(primary_err).__name__,
                primary_err,
            )
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 主模型响应异常，正在切换备用模型继续执行...",
                    phase="failover",
                )

            try:
                backup_request = request.override(model=self._backup_model)
                return await handler(backup_request)
            except Exception as backup_err:
                logger.error(
                    "[DeepAgentGuard:%s] Backup model also failed (%s: %s).",
                    self._worker_name,
                    type(backup_err).__name__,
                    backup_err,
                )
                try:
                    raise backup_err from primary_err
                except Exception as chained_err:
                    self._raise_mapped_if_configured(chained_err)
                    raise
        except Exception as unexpected_err:
            self._raise_mapped_if_configured(unexpected_err)
            raise

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[Any]],
    ) -> Any:
        """工具执行级遥测透传与异常兜底"""
        tool_call = request.tool_call or {}
        tool_name = str(tool_call.get("name", "unknown_tool"))

        if self._emit_telemetry:
            emit_component_status(
                f"[{self._worker_name}] 正在调用工具: {tool_name}",
                phase="tool_running",
            )

        try:
            result = await handler(request)
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 工具完成: {tool_name}",
                    phase="tool_done",
                )
            return result
        except Exception as exc:
            # 保留 LangGraph 原生控制流异常（如 GraphInterrupt），绝不吞没人工审批中断信号
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt"):
                raise
            logger.warning(
                "[DeepAgentGuard:%s] Tool '%s' raised %s: %s",
                self._worker_name,
                tool_name,
                type(exc).__name__,
                exc,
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
        raise mapped from exc
