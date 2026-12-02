# /graphs/master_graph.py
import logging
from typing import Any, Literal, Optional, Sequence
from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph

from protocols import (
    AgentResolverProtocol,
    ExceptionMapperProtocol,
    ExceptionRecoveryProtocol,
    IntentRecognizerProtocol,
    RouterProtocol,
)
from schemas import TargetDomain
from infra import log_execution
from graphs.state import MasterAgentState
from graphs.intent_graph import create_intent_node
from graphs.routing_graph import create_routing_node
from graphs.execution_graph import (
    create_execution_node,
    create_streaming_execution_node,
)
from graphs.recovery_graph import create_recovery_node
from graphs.guards import wrap_recovery_node, DEFAULT_MAX_RECOVERY_ATTEMPTS
from graphs.middlewares import GraphMiddlewareProtocol, compose_middlewares

logger = logging.getLogger(__name__)

# 永久 4+1 核心节点标识
INTENT_NODE = "intent_recognition"
ROUTING_NODE = "routing"
EXECUTION_NODE = TargetDomain.EXECUTION.value
RECOVERY_NODE = "recovery_node"


def _route_after_intent(
    state: MasterAgentState,
) -> Literal["recovery_node", "routing", "__end__"]:
    """意图节点出口（含 entry_middlewares 拦截出口）：异常转自愈，终止态直达 END，正常进路由"""
    if state.get("failure_context") is not None:
        return RECOVERY_NODE
    if state.get("is_terminal", False):
        return END
    return ROUTING_NODE


def _route_after_routing(
    state: MasterAgentState,
) -> Literal["recovery_node", "execution", "__end__"]:
    """路由节点出口：异常转自愈，终止态直达 END，正常进入多态执行层"""
    if state.get("failure_context") is not None:
        return RECOVERY_NODE
    if state.get("is_terminal", False):
        return END
    if state.get("route_decision") is None:
        return RECOVERY_NODE
    return EXECUTION_NODE


def _route_after_execution(
    state: MasterAgentState,
) -> Literal["recovery_node", "__end__"]:
    """执行节点出口（含 execution_middlewares 拦截出口）：异常转自愈，其余正常结束"""
    if state.get("failure_context") is not None:
        return RECOVERY_NODE
    return END


def _route_after_recovery(
    state: MasterAgentState,
) -> Literal["intent_recognition", "routing", "execution", "__end__"]:
    """
    自愈节点统一出口：
    - 若自愈已直接还原出目标业务产物 (recovered_data is not None)，推进到下一阶段；
    - 若仅恢复外部运行环境 (recovered_data is None)，重放原故障节点；
    - 若无法自愈或触发熔断 (is_terminal=True)，安全终止。
    """
    outcome = state.get("recovery_outcome")
    if (
        outcome is None
        or not getattr(outcome, "is_recovered", False)
        or state.get("is_terminal", False)
    ):
        return END

    raw_failed = state.get("_last_failed_node") or ""

    # 归一化前缀：子执行器与执行中间件均归属 EXECUTION_NODE；入口中间件归属 INTENT_NODE
    if raw_failed.startswith(("agent_execution:", "middleware:knowledge_rag", "middleware:route_approval", "middleware:memory_commit")):
        normalized_node = EXECUTION_NODE
    elif raw_failed.startswith("middleware:"):
        normalized_node = INTENT_NODE
    else:
        normalized_node = raw_failed

    # 情况 A：自愈插件已直接还原出该阶段的合法产物 -> 直接推进至下一阶段
    if getattr(outcome, "recovered_data", None) is not None:
        if normalized_node == INTENT_NODE:
            return ROUTING_NODE
        if normalized_node == ROUTING_NODE:
            return EXECUTION_NODE

    # 情况 B：仅恢复外部环境（无 recovered_data）-> 重放原故障阶段
    if normalized_node in (INTENT_NODE, ROUTING_NODE, EXECUTION_NODE):
        return normalized_node  # type: ignore[return-value]

    return END


@log_execution("build_master_agent_graph")
def build_master_agent_graph(
    intent_recognizer: IntentRecognizerProtocol,
    router: RouterProtocol,
    agent_resolver: AgentResolverProtocol,
    recovery_manager: ExceptionRecoveryProtocol,
    map_exception: ExceptionMapperProtocol,
    entry_middlewares: Sequence[GraphMiddlewareProtocol] = (),
    execution_middlewares: Sequence[GraphMiddlewareProtocol] = (),
    checkpointer: Optional[Any] = None,
    max_recovery_attempts: int = DEFAULT_MAX_RECOVERY_ATTEMPTS,
    enable_streaming: bool = False,
) -> CompiledStateGraph:
    """
    【封版】4+1 极简主控状态图构建器（全依赖倒置 + 洋葱模型中间件扩展槽）：
    永久固定拓扑：
    START -> [entry_middlewares] intent_recognition -> routing
          -> [execution_middlewares] execution -> END
          (任意阶段/中间件异常 -> recovery_node 自愈闭环)
    """
    workflow = StateGraph(MasterAgentState)

    raw_intent_node = create_intent_node(intent_recognizer, map_exception=map_exception)
    raw_routing_node = create_routing_node(router, map_exception=map_exception)
    raw_execution_node = (
        create_streaming_execution_node(agent_resolver, map_exception=map_exception)
        if enable_streaming
        else create_execution_node(agent_resolver, map_exception=map_exception)
    )

    # 挂载洋葱中间件管线（内置统一异常边界与 GraphInterrupt 放行）
    wrapped_intent_node = compose_middlewares(
        raw_intent_node, entry_middlewares, map_exception=map_exception
    )
    wrapped_execution_node = compose_middlewares(
        raw_execution_node, execution_middlewares, map_exception=map_exception
    )

    workflow.add_node(INTENT_NODE, wrapped_intent_node)
    workflow.add_node(ROUTING_NODE, raw_routing_node)
    workflow.add_node(EXECUTION_NODE, wrapped_execution_node)
    workflow.add_node(
        RECOVERY_NODE,
        wrap_recovery_node(
            create_recovery_node(recovery_manager),
            max_attempts=max_recovery_attempts,
        ),
    )

    # 永久固定的 4+1 拓扑连边
    workflow.add_edge(START, INTENT_NODE)

    workflow.add_conditional_edges(
        INTENT_NODE,
        _route_after_intent,
        {
            RECOVERY_NODE: RECOVERY_NODE,
            ROUTING_NODE: ROUTING_NODE,
            END: END,
        },
    )

    workflow.add_conditional_edges(
        ROUTING_NODE,
        _route_after_routing,
        {
            RECOVERY_NODE: RECOVERY_NODE,
            EXECUTION_NODE: EXECUTION_NODE,
            END: END,
        },
    )

    workflow.add_conditional_edges(
        EXECUTION_NODE,
        _route_after_execution,
        {
            RECOVERY_NODE: RECOVERY_NODE,
            END: END,
        },
    )

    workflow.add_conditional_edges(
        RECOVERY_NODE,
        _route_after_recovery,
        {
            INTENT_NODE: INTENT_NODE,
            ROUTING_NODE: ROUTING_NODE,
            EXECUTION_NODE: EXECUTION_NODE,
            END: END,
        },
    )

    return workflow.compile(checkpointer=checkpointer)
