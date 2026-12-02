# /graphs/stage_compiler.py
import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Sequence, Set

from langgraph.graph import START, END, StateGraph

from graphs.state import MasterAgentState

logger = logging.getLogger(__name__)

RECOVERY_NODE = "recovery_node"
FINISH_FLOW = "__finish_flow__"


@dataclass(frozen=True)
class StageSpec:
    """不可变阶段规格声明"""

    name: str
    node: Any
    enabled: bool = True
    custom_router: Optional[Callable[[MasterAgentState, str, Set[str]], str]] = None
    extra_targets: Sequence[str] = ()
    stage_prefixes: Sequence[str] = ()


def _normalize_failed_stage(
    failed_stage: Optional[str],
    prefix_map: Dict[str, str],
) -> str:
    """将子图内部前缀（如 'knowledge:fast_retrieve'）归一化为主图节点名"""
    if not failed_stage:
        return ""
    for prefix, stage_name in prefix_map.items():
        if failed_stage.startswith(prefix):
            return stage_name
    return failed_stage


def _build_prefix_map(stages: Sequence[StageSpec]) -> Dict[str, str]:
    """构建前缀 -> 主图节点名映射表"""
    prefix_map: Dict[str, str] = {}
    for spec in stages:
        if not spec.enabled:
            continue
        for prefix in spec.stage_prefixes:
            prefix_map[prefix] = spec.name
    return prefix_map


def _make_default_router(
    default_next: str,
) -> Callable[[MasterAgentState, str, Set[str]], str]:
    """默认兜底路由：无 custom_router 时直接返回 default_next"""
    def _router(state: MasterAgentState, _next: str, _active: Set[str]) -> str:
        return default_next
    return _router


def _make_exit_router(
    stage_spec: StageSpec,
    default_next: str,
    active_stage_names: Set[str],
) -> Callable[[MasterAgentState], str]:
    """为单个活跃阶段生成统一出口路由函数：
    1. 优先拦截 failure_context → RECOVERY_NODE
    2. 其次拦截 is_terminal → FINISH_FLOW
    3. 正常态执行 custom_router(state, default_next, active_stage_names) 或推进至 default_next
    """
    custom_router = stage_spec.custom_router
    if custom_router is not None:
        effective_router = custom_router
    else:
        effective_router = _make_default_router(default_next)

    def _exit_router(state: MasterAgentState) -> str:
        if state.get("failure_context") is not None:
            return RECOVERY_NODE
        if state.get("is_terminal", False):
            return FINISH_FLOW
        return effective_router(state, default_next, active_stage_names)

    return _exit_router


def _make_recovery_router(
    active_stages: Sequence[StageSpec],
    prefix_map: Dict[str, str],
    active_stage_names: Set[str],
    finish_flow_target: str,
) -> Callable[[MasterAgentState], str]:
    """构建自愈节点出口路由函数：
    - 若 recovery_outcome.is_recovered=True 且 recovered_data is not None → 推进至下一活跃阶段
    - 若 recovery_outcome.is_recovered=True 但 recovered_data is None → 重放原故障阶段
    - 否则 → FINISH_FLOW
    """
    stage_order = [s.name for s in active_stages]
    next_stage_map: Dict[str, str] = {}
    for i, name in enumerate(stage_order):
        if i + 1 < len(stage_order):
            next_stage_map[name] = stage_order[i + 1]

    stage_has_custom_router: Dict[str, bool] = {
        s.name: s.custom_router is not None for s in active_stages
    }

    def _recovery_router(state: MasterAgentState) -> str:
        outcome = state.get("recovery_outcome")
        if (
            outcome is not None
            and getattr(outcome, "is_recovered", False)
            and not state.get("is_terminal", False)
        ):
            raw_last_node = state.get("_last_failed_node") or ""
            last_node = _normalize_failed_stage(raw_last_node, prefix_map)

            if getattr(outcome, "recovered_data", None) is not None:
                next_stage = next_stage_map.get(last_node)
                if next_stage is not None:
                    if stage_has_custom_router.get(next_stage, False):
                        spec = next(s for s in active_stages if s.name == next_stage)
                        following_stage = next_stage_map.get(next_stage, FINISH_FLOW)
                        return spec.custom_router(state, following_stage, active_stage_names)
                    return next_stage

            if last_node in active_stage_names:
                return last_node

        return FINISH_FLOW

    return _recovery_router


def compile_stage_pipeline(
    stages: Sequence[StageSpec],
    workflow: StateGraph,
    recovery_node: Any,
    terminal_stage: Optional[StageSpec] = None,
) -> None:
    """声明式阶段管线编译器：将 StageSpec 序列自动编译为主干拓扑、条件路由与自愈恢复映射。

    Args:
        stages: 有序的阶段规格声明列表
        workflow: 待编译的 StateGraph 实例
        recovery_node: 已包装的自愈节点函数
        terminal_stage: 可选终端阶段（如 memory_commit），enabled=True 时作为 FINISH_FLOW 的目标
    """
    active_stages = [s for s in stages if s.enabled]
    if not active_stages:
        raise ValueError("compile_stage_pipeline: 至少需要一个 enabled=True 的阶段")

    active_stage_names: Set[str] = {s.name for s in active_stages}
    prefix_map = _build_prefix_map(stages)

    has_terminal = terminal_stage is not None and terminal_stage.enabled
    finish_flow_target = terminal_stage.name if has_terminal else END

    workflow.add_node(RECOVERY_NODE, recovery_node)

    if has_terminal:
        workflow.add_node(terminal_stage.name, terminal_stage.node)
        workflow.add_edge(terminal_stage.name, END)

    for spec in active_stages:
        workflow.add_node(spec.name, spec.node)

    workflow.add_edge(START, active_stages[0].name)

    for i, spec in enumerate(active_stages):
        is_last = (i == len(active_stages) - 1)
        default_next = FINISH_FLOW if is_last else active_stages[i + 1].name

        exit_router = _make_exit_router(spec, default_next, active_stage_names)

        target_map: Dict[str, Any] = {
            RECOVERY_NODE: RECOVERY_NODE,
            FINISH_FLOW: finish_flow_target,
        }

        if not is_last:
            target_map[default_next] = default_next

        for extra in spec.extra_targets:
            if extra == FINISH_FLOW:
                continue
            if extra in active_stage_names and extra not in target_map:
                target_map[extra] = extra

        workflow.add_conditional_edges(spec.name, exit_router, target_map)

    all_reachable_targets: Dict[str, Any] = {
        FINISH_FLOW: finish_flow_target,
    }
    for name in active_stage_names:
        all_reachable_targets[name] = name

    recovery_router = _make_recovery_router(
        active_stages, prefix_map, active_stage_names, finish_flow_target
    )
    workflow.add_conditional_edges(RECOVERY_NODE, recovery_router, all_reachable_targets)

    logger.info(
        "[StageCompiler] 编译完成: %d 个活跃阶段, terminal=%s, 前缀映射=%s",
        len(active_stages),
        terminal_stage.name if has_terminal else "END",
        list(prefix_map.keys()),
    )
