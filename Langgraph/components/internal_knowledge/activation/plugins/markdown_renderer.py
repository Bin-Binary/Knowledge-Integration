# /components/internal_knowledge/activation/plugins/markdown_renderer.py
"""默认渲染算子：正向出边白名单 BFS 扩散 + 静态认知前缀（L0 头部 / 入口约束 / 背景约束 / 证据句柄）。"""
from __future__ import annotations

from typing import Any, List, Tuple

from components.internal_knowledge.activation.models import ScoredFrameEntry
from components.internal_knowledge.activation.registry import (
    ActivationPluginRegistry,
    ActivationStage,
)
from components.internal_knowledge.schemas.frame import FrameRelationType

SEE_ALSO_VALUE = FrameRelationType.SEE_ALSO.value
L0_HEADER = "## L0 · 领域知识激活上下文"
ENTRY_HEADER = "### 入口框架约束"
BACKGROUND_HEADER = "### 背景框架约束（正向出边扩散）"
SOURCE_HEADER = "### 原文证据句柄（按需懒水合）"


@ActivationPluginRegistry.register(
    ActivationStage.RENDER, "markdown_cognitive_prefix", is_default=True
)
class MarkdownRenderer:
    """静态认知前缀渲染算子：只沿正向出边扩散（排除 See also，严禁沿入边下钻）"""

    def __init__(self, storage: Any) -> None:
        self._storage = storage

    def _diffuse(self, entry_names: List[str], max_hops: int) -> List[str]:
        """单向出边白名单 BFS：仅沿有效语义出边扩散 max_hops 跳"""
        edges = self._storage.snapshot.out_edges
        visited = set(entry_names)
        frontier = list(entry_names)
        diffused: List[str] = []
        for _ in range(max(max_hops, 0)):
            next_frontier: List[str] = []
            for node in frontier:
                for relation, neighbor in edges.get(node, ()):
                    if relation == SEE_ALSO_VALUE or neighbor in visited:
                        continue
                    visited.add(neighbor)
                    diffused.append(neighbor)
                    next_frontier.append(neighbor)
            frontier = next_frontier
        return diffused

    def _collect_source_ids(self, entry_names: List[str], diffused: List[str]) -> List[str]:
        """聚合去重入口与背景框架的证据切片句柄"""
        frames = self._storage.snapshot.frames_by_name
        ids: List[str] = []
        for name in entry_names + diffused:
            frame = frames.get(name)
            if frame is None:
                continue
            for info_id in frame.source_info_ids:
                if info_id not in ids:
                    ids.append(info_id)
        return ids

    def _render_prefix(
        self,
        entries: List[ScoredFrameEntry],
        diffused: List[str],
        source_ids: List[str],
    ) -> str:
        """渲染 L0 固定结构头部 + 入口/背景约束 + 证据句柄清单"""
        frames = self._storage.snapshot.frames_by_name
        lines: List[str] = [L0_HEADER, "", ENTRY_HEADER]
        for entry in entries:
            frame = frames.get(entry.frame_name)
            definition = frame.definition if frame else "未知定义"
            lines.append(f"- **{entry.frame_name}** (score={entry.score:.2f})：{definition}")
            if frame is not None:
                cores = ", ".join(element.name for element in frame.core_elements)
                lines.append(f"  - Core FEs（必填槽位）：{cores}")
        if diffused:
            lines.extend(["", BACKGROUND_HEADER])
            for name in diffused:
                frame = frames.get(name)
                lines.append(f"- **{name}**：{frame.definition if frame else '未知定义'}")
        lines.extend(["", SOURCE_HEADER])
        lines.extend(f"- {info_id}" for info_id in source_ids)
        return "\n".join(lines)

    def render(
        self, entry_frames: List[ScoredFrameEntry], max_hops: int
    ) -> Tuple[List[str], List[str], str]:
        """渲染入口：返回 (扩散背景框架, 聚合证据句柄, 静态认知前缀)"""
        entry_names = [entry.frame_name for entry in entry_frames]
        diffused = self._diffuse(entry_names, max_hops)
        source_ids = self._collect_source_ids(entry_names, diffused)
        prefix = self._render_prefix(entry_frames, diffused, source_ids)
        return diffused, source_ids, prefix