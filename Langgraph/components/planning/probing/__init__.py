# components/planning/probing/__init__.py
from __future__ import annotations

from typing import Any, List

from langchain_core.tools import BaseTool

from components.planning.probing.registry import GovernorProbeRegistry, ProbeProviderSpec
from components.planning.probing.sop_probe import SopContextExplorer


def collect_governor_probe_tools(**available_deps: Any) -> List[BaseTool]:
    """纵向聚合入口：自动发现并构建所有已注册的统筹者只读探测工具"""
    return GovernorProbeRegistry.build_tools(**available_deps)


async def collect_governor_initial_context(
    *,
    session_id: str,
    user_goal: str,
    **available_deps: Any,
) -> str:
    """纵向聚合入口：自动执行所有已注册的规划前宏观上下文勘探"""
    return await GovernorProbeRegistry.gather_initial_context(
        session_id=session_id,
        user_goal=user_goal,
        **available_deps,
    )


__all__ = [
    "GovernorProbeRegistry",
    "ProbeProviderSpec",
    "SopContextExplorer",
    "collect_governor_probe_tools",
    "collect_governor_initial_context",
]
