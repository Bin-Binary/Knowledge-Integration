# /components/internal_knowledge/storage/frame_topology.py
"""框架拓扑守卫：关系强度优先级、同对冲突覆盖合并与强层级 DAG 防环检测。"""
from __future__ import annotations

from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

from components.internal_knowledge.schemas.frame import (
    FrameDefinition,
    FrameOutgoingRelation,
    FrameRelationType,
)

HIERARCHICAL_RELATIONS: FrozenSet[FrameRelationType] = frozenset(
    {
        FrameRelationType.INHERITANCE,
        FrameRelationType.SUBFRAME,
        FrameRelationType.PERSPECTIVE_ON,
    }
)

RELATION_STRENGTH_PRIORITY: Dict[FrameRelationType, int] = {
    FrameRelationType.INHERITANCE: 7,
    FrameRelationType.PERSPECTIVE_ON: 6,
    FrameRelationType.SUBFRAME: 5,
    FrameRelationType.USING: 4,
    FrameRelationType.CAUSATIVE_OF: 3,
    FrameRelationType.INCHOATIVE_OF: 3,
    FrameRelationType.PRECEDES: 2,
    FrameRelationType.SEE_ALSO: 1,
}


def _hierarchy_graph(
    frames: Iterable[FrameDefinition], skip_edge: Optional[Tuple[str, str]] = None
) -> Dict[str, Set[str]]:
    """仅收集强层级出边；skip_edge 用于排除待校验的同一对边避免自证环路"""
    graph: Dict[str, Set[str]] = {}
    for frame in frames:
        for relation in frame.relations:
            if relation.relation_type not in HIERARCHICAL_RELATIONS:
                continue
            edge = (frame.frame_name, relation.target_frame)
            if edge == skip_edge:
                continue
            graph.setdefault(frame.frame_name, set()).add(relation.target_frame)
    return graph


def _reaches(graph: Dict[str, Set[str]], start: str, goal: str) -> bool:
    stack: List[str] = [start]
    visited: Set[str] = {start}
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        for neighbor in graph.get(node, ()):
            if neighbor not in visited:
                visited.add(neighbor)
                stack.append(neighbor)
    return False


def validate_no_hierarchy_cycle(
    frames: Sequence[FrameDefinition],
    source: str,
    target: str,
    relation_type: FrameRelationType,
) -> None:
    """《FrameNet II》Sec 6.1.5：强层级边 src -> tgt 前禁止 tgt 反向可达 src。

    Precedes 等非层级关系允许存在周期环路（如状态机循环），不参与本守卫。
    """
    if relation_type not in HIERARCHICAL_RELATIONS:
        return
    graph = _hierarchy_graph(frames, skip_edge=(source, target))
    if _reaches(graph, target, source):
        raise ValueError("检测到层级关系环路")


def merge_relations(
    existing: Sequence[FrameOutgoingRelation], incoming: Sequence[FrameOutgoingRelation]
) -> List[FrameOutgoingRelation]:
    """同一 (source_frame, target_frame) 冲突覆盖：强边覆盖弱边，弱边不降级，同级去重"""
    merged: Dict[str, FrameOutgoingRelation] = {}
    for relation in list(existing) + list(incoming):
        current = merged.get(relation.target_frame)
        if current is None:
            merged[relation.target_frame] = relation
            continue
        if (
            RELATION_STRENGTH_PRIORITY[relation.relation_type]
            > RELATION_STRENGTH_PRIORITY[current.relation_type]
        ):
            merged[relation.target_frame] = relation
    return list(merged.values())