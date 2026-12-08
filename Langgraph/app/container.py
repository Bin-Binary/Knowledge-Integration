# /app/container.py 
import inspect
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from langgraph.graph.state import CompiledStateGraph

from config import AgentSystemConfig
from schemas import AgentBusinessConfig, TargetDomain
from schemas.integration import IntegrationManifest
from protocols import (
    ContextWindowGuardProtocol,
    MemoryCommitterProtocol,
    HumanApprovalGateProtocol,
)
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from infra import HybridLangChainAdapter
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.skills.catalog_loader import SkillCatalog
from infra.tools import AggregatedToolRegistry
from infra.mcp.client_manager import McpClientManager
from components.intent import HybridIntentRecognizer
from components.routing import CatalogRouter
from components.recovery.registry import RecoveryPluginRegistry
from components.recovery.composite_recovery import CompositeRecoveryManager
from components.internal_knowledge import create_default_knowledge_engine
from components.planning import LLMPlanner
from components.agents import (
    PlanAndSolveAgent,
    AgentPluginCatalog,
    AgentRegistry,
)
from graphs import build_master_agent_graph
from graphs.middlewares import (
    GraphMiddlewareProtocol,
    ContextGuardMiddleware,
    KnowledgeRagMiddleware,
    RouteApprovalMiddleware,
    MemoryCommitMiddleware,
)
from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    SessionVaultPool,
)
from protocols import (
    ContextWindowGuardProtocol,
    MemoryCommitterProtocol,
    HumanApprovalGateProtocol,
    RuntimeMemoryProtocol,
)
from app.llm_factory import build_adapter_pool
from app.resilience_pipeline import ACTIVE_EXCEPTION_SPECS, RECOVERY_PIPELINE_ORDER

logger = logging.getLogger(__name__)



def _load_integration_manifest(config_path: str) -> Optional[IntegrationManifest]:
    """从 integrationagent.json 加载统一扩展清单，文件不存在时返回 None"""
    path = Path(config_path)
    if not path.is_file():
        logger.warning("[Container] 集成配置文件不存在，跳过外部扩展初始化: %s", path)
        return None

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        manifest = IntegrationManifest.model_validate(raw)
        logger.info(
            "[Container] 集成清单加载成功: %d 个 MCP 服务, %d 个 Skill 扫描目录",
            len(manifest.mcpServers),
            len(manifest.skills.dirs),
        )
        return manifest
    except Exception as exc:
        logger.error("[Container] 集成清单加载失败: %s", exc)
        return None


def _build_integration_components(
    sys_cfg: AgentSystemConfig,
    runtime_memory: Optional[RuntimeMemoryProtocol] = None,
) -> Tuple[Optional[SkillCatalogProtocol], ToolRegistryProtocol, Optional[McpClientManager]]:
    """装配外部扩展（SkillCatalog / McpClientManager）与全局自发现工具注册器"""
    skill_catalog: Optional[SkillCatalogProtocol] = None
    mcp_manager: Optional[McpClientManager] = None

    if sys_cfg.integration.enabled:
        manifest = _load_integration_manifest(sys_cfg.integration.config_path)
        if manifest is not None:
            manifest_dir = Path(sys_cfg.integration.config_path).resolve().parent
            skill_catalog = SkillCatalog(manifest=manifest, manifest_dir=manifest_dir)
            if manifest.mcpServers:
                mcp_manager = McpClientManager(manifest=manifest)

    kn_cfg = sys_cfg.internal_knowledge
    workspace_cfg = sys_cfg.agent_workspace

    tool_registry = AggregatedToolRegistry.build_from_catalog(
        # 仅限配置的 Agent 工作区白名单，不再混入 internal_knowledge 的 vault_root / workspace_root
        allowed_roots=workspace_cfg.resolved_allowed_roots(),
        require_approval_for_writes=False,
        skill_catalog=skill_catalog,
        node_executable=sys_cfg.integration.node_executable,
        # knowledge_vault_root 仅透传给 SkillScriptToolProvider 供受控脚本使用
        knowledge_vault_root=kn_cfg.vault_root if kn_cfg.enabled else None,
        mcp_manager=mcp_manager,
        runtime_memory=runtime_memory,
    )

    return skill_catalog, tool_registry, mcp_manager

def build_agent_registry(
    biz_cfg: AgentBusinessConfig,
    adapters: Dict[str, HybridLangChainAdapter],
    shared_deps: Optional[Dict[str, Any]] = None,
) -> AgentRegistry:
    """插件化自动扫描并装配所有业务执行器（自动发现并注入 KnowledgeAgent 等插件）"""
    AgentPluginCatalog.discover("components.agents")

    registry = AgentRegistry()
    plannable_executors: Dict[str, str] = {}
    extra_deps = shared_deps or {}

    for agent_id, spec in AgentPluginCatalog.all_specs().items():
        if agent_id == "plan_solve_agent":
            continue

        if agent_id == "knowledge_agent" and extra_deps.get("knowledge_engine") is None:
            logger.info("[Container] 知识引擎未启用，跳过注册 KnowledgeAgent")
            continue

        llm = adapters.get(spec.default_llm_role, adapters["executor"])
        sig = inspect.signature(spec.agent_cls.__init__)
        init_kwargs: Dict[str, Any] = {"llm_client": llm}
        for param_name in sig.parameters:
            if param_name in ("self", "llm_client"):
                continue
            if param_name in extra_deps:
                init_kwargs[param_name] = extra_deps[param_name]

        registry.register_instance(spec.agent_cls(**init_kwargs))
        if spec.plannable:
            plannable_executors[agent_id] = spec.description

    if plannable_executors:
        llm_planner = LLMPlanner(
            llm_client=adapters["planner"],
            available_executors=plannable_executors,
            default_executor="general_chat_agent",
            skill_catalog=extra_deps.get("skill_catalog"),
            collapse_redundant_steps=extra_deps.get("collapse_redundant_steps", True),
        )
        registry.register_instance(
            PlanAndSolveAgent(
                planner=llm_planner,
                resolver=registry,
                synthesizer_node=biz_cfg.route_catalog.default_fallback_node,
                max_replans=2,
                skill_catalog=extra_deps.get("skill_catalog"),
                skip_redundant_synthesis=extra_deps.get("skip_redundant_synthesis", True),
            )
        )


    active_ids = set(registry.list_active_ids())
    route_cfg = biz_cfg.route_catalog
    if route_cfg.default_fallback_node not in active_ids:
        raise ValueError(
            f"启动校验失败：default_fallback_node='{route_cfg.default_fallback_node}' 未在 AgentRegistry 中注册。"
        )
    for intent_name, spec in route_cfg.routes.items():
        if spec.target_domain == TargetDomain.EXECUTION and spec.target_node not in active_ids:
            raise ValueError(
                f"启动校验失败：意图 '{intent_name}' 路由指向的 '{spec.target_node}' 未在 AgentRegistry 中注册。"
            )

    return registry


def _build_resilience_components(
    sys_cfg: AgentSystemConfig,
    adapters: Dict[str, Any],
) -> Tuple[RegistryExceptionMapper, CompositeRecoveryManager]:
    exc_cfg = sys_cfg.exception_handling
    exception_mapper = RegistryExceptionMapper(
        default_category=exc_cfg.default_category,
        max_error_length=exc_cfg.max_error_length,
        enable_sanitization=exc_cfg.enable_sanitization,
    ).register_specs(ACTIVE_EXCEPTION_SPECS)

    handlers = RecoveryPluginRegistry.build_handlers(
        enabled_names=RECOVERY_PIPELINE_ORDER,
        shared_deps={
            "structured_llm": adapters["recovery"],
            "fallback_intent": exc_cfg.fallback_intent,
        },
    )
    recovery_manager = CompositeRecoveryManager(
        handlers=handlers,
        default_fallback_message=exc_cfg.default_fallback_message,
    )
    return exception_mapper, recovery_manager


def _build_graph_middlewares(
    knowledge_engine: Optional[Any],
    knowledge_max_iterations: int,
    context_guard: Optional[ContextWindowGuardProtocol],
    approval_gate: Optional[HumanApprovalGateProtocol],
    memory_committer: Optional[MemoryCommitterProtocol],
) -> Tuple[List[GraphMiddlewareProtocol], List[GraphMiddlewareProtocol]]:
    """组装入口洋葱中间件管线与执行期洋葱中间件管线（未来横向新增切面只需在此追加实例）"""
    entry_middlewares: List[GraphMiddlewareProtocol] = []
    if context_guard is not None:
        entry_middlewares.append(ContextGuardMiddleware(guard=context_guard))

    # 洋葱执行顺序（由外向内）：MemoryCommit(出口落盘) -> RouteApproval(审批拦截) -> KnowledgeRag(前置检索) -> Execution
    execution_middlewares: List[GraphMiddlewareProtocol] = []
    if memory_committer is not None:
        execution_middlewares.append(MemoryCommitMiddleware(committer=memory_committer))
    if approval_gate is not None:
        execution_middlewares.append(RouteApprovalMiddleware(gate=approval_gate))
    if knowledge_engine is not None:
        execution_middlewares.append(
            KnowledgeRagMiddleware(
                engine=knowledge_engine,
                max_iterations=knowledge_max_iterations,
            )
        )

    return entry_middlewares, execution_middlewares


def _build_core_dependencies(
    sys_cfg: AgentSystemConfig,
    biz_cfg: AgentBusinessConfig,
) -> Tuple[Dict[str, Any], Optional[Any], int, Optional[McpClientManager]]:
    """内部公共依赖组装：确保连接池、插件注册表与知识引擎只实例化一次"""
    adapters = build_adapter_pool(sys_cfg)

    recognizer = HybridIntentRecognizer(
        catalog=biz_cfg.intent_catalog,
        llm_client=adapters["intent"],
        context_window_turns=sys_cfg.intent_recognition.context_window_turns,
        min_confidence=sys_cfg.intent_recognition.confidence_threshold,
    )
    exception_mapper, recovery_manager = _build_resilience_components(
        sys_cfg, adapters
    )
    router = CatalogRouter(catalog=biz_cfg.route_catalog)

    knowledge_cfg = sys_cfg.internal_knowledge
    knowledge_engine = (
        create_default_knowledge_engine(
            llm_client=adapters["knowledge"],
            vault_root=knowledge_cfg.vault_root,
            workspace_root=knowledge_cfg.workspace_root,
            quality_threshold=knowledge_cfg.quality_threshold,
            max_concurrency=knowledge_cfg.max_concurrency,
            organize_timeout_seconds=knowledge_cfg.organize_timeout_seconds,
        )
        if knowledge_cfg.enabled
        else None
    )
    # [新增] 实例化同构记忆引擎运行时路由（会话工作记忆落在 <vault_root>/../runtime_memory）
    runtime_memory = (
        IsomorphicMemoryRouter(
            MemoryOpContext(
                pool=SessionVaultPool(runtime_root=knowledge_cfg.runtime_memory_root),
                global_storage=getattr(knowledge_engine, "storage", None),
                global_engine=knowledge_engine,
            )
        )
        if knowledge_cfg.enabled and knowledge_engine is not None
        else None
    )

    skill_catalog, tool_registry, mcp_manager = _build_integration_components(
        sys_cfg,
        runtime_memory=runtime_memory,
    )

    agent_registry = build_agent_registry(
        biz_cfg,
        adapters,
        shared_deps={
            "knowledge_engine": knowledge_engine,
            "max_iterations": knowledge_cfg.max_iterations,
            "skill_catalog": skill_catalog,
            "tool_registry": tool_registry,
            "exception_mapper": exception_mapper,          # [新增] 注入给 DeepAgentWorkerRunner
            "workspace_root": sys_cfg.agent_workspace.workspace_root,  # [新增] 注入配置化的工作区根目录
            "skip_redundant_synthesis": sys_cfg.planning.skip_redundant_synthesis,  # [新增] 末步已是汇总节点时跳过重复汇总
            "collapse_redundant_steps": sys_cfg.planning.collapse_redundant_steps,  # [新增] 规划期收敛同类型汇总步骤
        },
    )

    base_graph_deps = {
        "intent_recognizer": recognizer,
        "router": router,
        "agent_resolver": agent_registry,
        "recovery_manager": recovery_manager,
        "map_exception": exception_mapper,
    }

    return base_graph_deps, knowledge_engine, knowledge_cfg.max_iterations, mcp_manager


def assemble_master_graph(
    sys_cfg: AgentSystemConfig,
    biz_cfg: AgentBusinessConfig,
    *,
    checkpointer: Optional[Any] = None,
    context_guard: Optional[ContextWindowGuardProtocol] = None,
    approval_gate: Optional[HumanApprovalGateProtocol] = None,
    memory_committer: Optional[MemoryCommitterProtocol] = None,
) -> CompiledStateGraph:
    """组装全部具体组件与洋葱中间件并注入 4+1 主控状态图"""
    base_deps, knowledge_engine, kn_max_iter, _ = _build_core_dependencies(sys_cfg, biz_cfg)
    entry_mws, exec_mws = _build_graph_middlewares(
        knowledge_engine=knowledge_engine,
        knowledge_max_iterations=kn_max_iter,
        context_guard=context_guard,
        approval_gate=approval_gate,
        memory_committer=memory_committer,
    )
    return build_master_agent_graph(
        **base_deps,
        entry_middlewares=entry_mws,
        execution_middlewares=exec_mws,
        checkpointer=checkpointer,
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
    """同时装配标准图、流式图与 MCP 连接池管理器，共享同一份底层依赖与中间件实例。"""
    base_deps, knowledge_engine, kn_max_iter, mcp_manager = _build_core_dependencies(
        sys_cfg, biz_cfg
    )
    entry_mws, exec_mws = _build_graph_middlewares(
        knowledge_engine=knowledge_engine,
        knowledge_max_iterations=kn_max_iter,
        context_guard=context_guard,
        approval_gate=approval_gate,
        memory_committer=memory_committer,
    )
    shared_kwargs = dict(
        **base_deps,
        entry_middlewares=entry_mws,
        execution_middlewares=exec_mws,
        checkpointer=checkpointer,
    )
    standard_graph = build_master_agent_graph(**shared_kwargs, enable_streaming=False)
    streaming_graph = build_master_agent_graph(**shared_kwargs, enable_streaming=True)
    return standard_graph, streaming_graph, mcp_manager