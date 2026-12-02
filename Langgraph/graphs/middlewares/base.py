# /graphs/middlewares/base.py
import functools
import inspect
import logging
from typing import Any, Awaitable, Callable, Dict, Protocol, Sequence, runtime_checkable

from langgraph.errors import GraphInterrupt

from graphs.state import MasterAgentState, extract_domain_context_from_state
from protocols import ExceptionMapperProtocol

logger = logging.getLogger(__name__)

NextNodeFn = Callable[[MasterAgentState], Awaitable[Dict[str, Any]]]


@runtime_checkable
class GraphMiddlewareProtocol(Protocol):
    """图级洋葱模型中间件协议：支持环绕拦截、状态增强与横切治理"""

    @property
    def middleware_id(self) -> str:
        """中间件唯一标识（用于日志追踪与 failed_stage 归因）"""
        ...

    async def __call__(
        self,
        state: MasterAgentState,
        next_fn: NextNodeFn,
    ) -> Dict[str, Any]:
        """洋葱模型环绕执行：可预处理 state -> 调用 await next_fn(state) -> 后处理合并增量更新"""
        ...


def compose_middlewares(
    core_node: Callable[[MasterAgentState], Any],
    middlewares: Sequence[GraphMiddlewareProtocol],
    map_exception: ExceptionMapperProtocol,
) -> NextNodeFn:
    """
    将中间件列表按洋葱模型折叠包裹核心节点（middlewares[0] 在最外层）：
    1. 统一兼容同步/异步核心节点；
    2. 为每个中间件独立包裹异常边界，捕获异常自动转为 FailureContext 交由 recovery_node；
    3. 显式放行 GraphInterrupt（审批门断点挂起异常），严禁吞没。
    """

    async def _invoke_core(state: MasterAgentState) -> Dict[str, Any]:
        res = core_node(state)
        return await res if inspect.isawaitable(res) else (res or {})

    if not middlewares:
        return _invoke_core

    def _wrap_single(
        mw: GraphMiddlewareProtocol,
        inner_fn: NextNodeFn,
    ) -> NextNodeFn:
        @functools.wraps(mw.__call__)
        async def _guarded_layer(state: MasterAgentState) -> Dict[str, Any]:
            try:
                return await mw(state, inner_fn)
            except GraphInterrupt:
                # 必须裸露放行 LangGraph 原生断点挂起异常
                raise
            except Exception as exc:
                current_input, _ = extract_domain_context_from_state(state)
                prev = state.get("failure_context")
                failure_ctx = map_exception(
                    exc,
                    trace_id=state.get("trace_id", "unknown_trace"),
                    failed_stage=f"middleware:{mw.middleware_id}",
                    user_query=current_input,
                    retry_count=prev.retry_count if prev else 0,
                )
                logger.warning(
                    "[GraphMiddleware:%s] Caught [%s]: %s",
                    mw.middleware_id,
                    failure_ctx.category,
                    failure_ctx.error_message,
                )
                return {"failure_context": failure_ctx, "recovery_outcome": None}

        return _guarded_layer

    wrapped: NextNodeFn = _invoke_core
    for mw in reversed(middlewares):
        wrapped = _wrap_single(mw, wrapped)

    return wrapped
