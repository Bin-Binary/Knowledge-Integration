# app/container.py
from __future__ import annotations

from typing import Any, Optional, Tuple

from langgraph.graph.state import CompiledStateGraph

from app.assembly import ContainerAssemblyRegistry
from components.internal_knowledge.memory import UserMemoryStore, get_user_memory_store
from config import AgentSystemConfig
from graphs import build_master_agent_graph
from graphs.middlewares import (
    ContextGuardMiddleware,
    GraphMiddlewareProtocol,
    KnowledgeRagMiddleware,
    MemoryCommitMiddleware,
    RouteApprovalMiddleware,
)
from infra.mcp.client_manager import McpClientManager
from protocols import (
    ContextWindowGuardProtocol,
    HumanApprovalGateProtocol,
    MemoryCommitterProtocol,
)
from schemas import AgentBusinessConfig

def _build_graph_middlewares(
    services: dict[str, Any],
    context_guard: Optional[ContextWindowGuardProtocol],
    approval_gate: Optional[HumanApprovalGateProtocol],
    memory_committer: Optional[MemoryCommitterProtocol],
    memory_recall_top_k: int = 6,
) -> Tuple[list[GraphMiddlewareProtocol], list[GraphMiddlewareProtocol]]:
    entry_mws: list[GraphMiddlewareProtocol] = (
        [ContextGuardMiddleware(guard=context_guard)] if context_guard is not None else []
    )
    exec_mws: list[GraphMiddlewareProtocol] = []
    if memory_committer is not None:
        exec_mws.append(MemoryCommitMiddleware(committer=memory_committer))
    if approval_gate is not None:
        exec_mws.append(RouteApprovalMiddleware(gate=approval_gate))
    if services.get("knowledge_engine") is not None:
        exec_mws.append(
            KnowledgeRagMiddleware(
                engine=services["knowledge_engine"],
                max_iterations=services.get("knowledge_max_iterations", 1),
                runtime_memory=services.get("runtime_memory"),
                working_top_k=memory_recall_top_k,
            )
        )
    return entry_mws, exec_mws

def build_user_memory_store(sys_cfg: AgentSystemConfig) -> Optional[UserMemoryStore]:
    """按配置解析进程内共享的 L3 用户级记忆存储（知识库或 L3 未启用时返回 None）"""
    if not sys_cfg.internal_knowledge.enabled:
        return None
    l3_cfg = sys_cfg.execution_budget.l3
    if not l3_cfg.enabled:
        return None
    return get_user_memory_store(
        root=l3_cfg.resolved_root(),
        salt=l3_cfg.salt,
        retention_days=l3_cfg.retention_days,
    )


def assemble_master_graph(
    sys_cfg: AgentSystemConfig,
    biz_cfg: AgentBusinessConfig,
    *,
    checkpointer: Optional[Any] = None,
    context_guard: Optional[ContextWindowGuardProtocol] = None,
    approval_gate: Optional[HumanApprovalGateProtocol] = None,
    memory_committer: Optional[MemoryCommitterProtocol] = None,
) -> CompiledStateGraph:
    services = ContainerAssemblyRegistry.run_all(sys_cfg, biz_cfg).services
    budget = sys_cfg.execution_budget
    entry_mws, exec_mws = _build_graph_middlewares(
        services,
        context_guard,
        approval_gate,
        memory_committer,
        memory_recall_top_k=budget.defaults.memory_recall_top_k,
    )
    return build_master_agent_graph(
        **services["base_graph_deps"],
        entry_middlewares=entry_mws,
        execution_middlewares=exec_mws,
        checkpointer=checkpointer,
        max_recovery_attempts=budget.defaults.max_recovery_attempts,
    )

def assemble_dual_graphs(
    sys_cfg: AgentSystemConfig,
    biz_cfg: AgentBusinessConfig,
    *,
    checkpointer: Optional[Any] = None,
    context_guard: Optional[ContextWindowGuardProtocol] = None,
    approval_gate: Optional[HumanApprovalGateProtocol] = None,
    memory_committer: Optional[MemoryCommitterProtocol] = None,
) -> Tuple[CompiledStateGraph, CompiledStateGraph, Optional[McpClientManager]]:
    services = ContainerAssemblyRegistry.run_all(sys_cfg, biz_cfg).services
    budget = sys_cfg.execution_budget
    entry_mws, exec_mws = _build_graph_middlewares(
        services,
        context_guard,
        approval_gate,
        memory_committer,
        memory_recall_top_k=budget.defaults.memory_recall_top_k,
    )
    shared = dict(
        max_recovery_attempts=budget.defaults.max_recovery_attempts,
        **services["base_graph_deps"],
        entry_middlewares=entry_mws,
        execution_middlewares=exec_mws,
        checkpointer=checkpointer,
    )
    return (
        build_master_agent_graph(**shared, enable_streaming=False),
        build_master_agent_graph(**shared, enable_streaming=True),
        services.get("mcp_manager"),
    )
