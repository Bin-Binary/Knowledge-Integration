from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Set

from knowledge_engine.frame_resolver.domain.models import (
    DiffusedFrameContext,
    FrameElementDef,
    FrameRelationType,
    FrameTopologyView,
)
from knowledge_engine.frame_resolver.domain.protocols import FrameProvider

# 强扩散关系集合：向上递归带出父框架/背景框架定义与 Core FEs 约束
_STRONG_DIFFUSION_TYPES = {
    FrameRelationType.INHERITS_FROM,
    FrameRelationType.USES,
    FrameRelationType.PERSPECTIVE_ON,
}


class FrameTopologyExplorer:
    """
    本体拓扑探索与运行期前缀扩散器（只读原子能力）：
    - 仅依赖 FrameProvider 只读协议
    - 专为规划代理（Planner）与场景代理提供图谱邻接视图及高密度认知前缀
    """

    def __init__(self, frame_provider: FrameProvider) -> None:
        self._provider = frame_provider

    def get_full_topology(self, frame_name: str) -> Optional[FrameTopologyView]:
        """获取单个框架的双向完整拓扑视图（含内存推导的反向边与 See also 对比提示）"""
        frame = self._provider.get_frame(frame_name)
        if frame is None:
            return None

        incoming = self._provider.get_incoming_relations(frame_name)
        return FrameTopologyView(
            frame=frame,
            outgoing_relations=list(frame.relations),
            incoming_relations=incoming,
        )

    def diffuse_prefix(
        self,
        frame_name: str,
        max_depth: int = 2,
    ) -> Optional[DiffusedFrameContext]:
        """
        按运行期前缀扩散策略生成精简认知上下文：
        1. Inherits from / Uses / Perspective on -> 强扩散（向上合并 Core FEs 与背景定义）
        2. Subframe of -> 中扩散（带出所属宏观流程）
        3. Precedes / Is Causative of / Is Inchoative of -> 时序与因果扩散（生成下一步预期动作提示）
        4. 反向入边 Is Preceded by -> 生成前置依赖提示
        5. See also -> 严格隔离，绝不参与自动扩散
        """
        anchor = self._provider.get_frame(frame_name)
        if anchor is None:
            return None

        merged_cores: Dict[str, FrameElementDef] = {
            fe.name: fe for fe in anchor.frame_elements if fe.is_core
        }
        peripherals: List[FrameElementDef] = [
            fe for fe in anchor.frame_elements if not fe.is_core
        ]
        inherited_backgrounds: List[str] = []
        macro_workflows: List[str] = []
        next_step_hints: List[str] = []
        prev_step_hints: List[str] = []

        # 1. BFS 向上强扩散（带防环 visited 集合）
        visited: Set[str] = {frame_name}
        queue: deque[tuple[str, int]] = deque([(frame_name, 0)])

        while queue:
            curr_name, depth = queue.popleft()
            curr_frame = self._provider.get_frame(curr_name)
            if curr_frame is None:
                continue

            for rel in curr_frame.relations:
                target_name = rel.target_frame
                # See also 严格禁止自动扩散
                if rel.relation_type == FrameRelationType.SEE_ALSO:
                    continue

                if rel.relation_type in _STRONG_DIFFUSION_TYPES and depth < max_depth:
                    if target_name not in visited:
                        visited.add(target_name)
                        parent_obj = self._provider.get_frame(target_name)
                        if parent_obj is not None:
                            inherited_backgrounds.append(
                                f"[{rel.relation_type.value} -> {target_name}]: {parent_obj.definition}"
                            )
                            for p_fe in parent_obj.frame_elements:
                                if p_fe.is_core and p_fe.name not in merged_cores:
                                    merged_cores[p_fe.name] = p_fe
                            queue.append((target_name, depth + 1))

                elif depth == 0:
                    # 仅对锚点框架的一跳流程/时序/因果边生成导航提示
                    if rel.relation_type == FrameRelationType.SUBFRAME_OF:
                        macro_obj = self._provider.get_frame(target_name)
                        desc = f": {macro_obj.definition}" if macro_obj else ""
                        macro_workflows.append(f"所属宏观流程 [{target_name}]{desc}")

                    elif rel.relation_type in (
                        FrameRelationType.PRECEDES,
                        FrameRelationType.IS_CAUSATIVE_OF,
                        FrameRelationType.IS_INCHOATIVE_OF,
                    ):
                        next_step_hints.append(f"[{rel.relation_type.value}] -> {target_name}")

        # 2. 检查锚点框架的反向入边（提取前置步骤与子步骤提示）
        for inc in self._provider.get_incoming_relations(frame_name):
            if inc.relation_type == "Is Preceded by":
                prev_step_hints.append(f"前置依赖步骤: {inc.source_frame}")
            elif inc.relation_type == "Has Subframe(s)":
                macro_workflows.append(f"包含子阶段: {inc.source_frame}")

        return DiffusedFrameContext(
            anchor_frame_name=anchor.frame_name,
            anchor_definition=anchor.definition,
            merged_core_elements=list(merged_cores.values()),
            peripheral_elements=peripherals,
            inherited_backgrounds=inherited_backgrounds,
            macro_workflows=macro_workflows,
            next_step_hints=next_step_hints,
            prev_step_hints=prev_step_hints,
        )
