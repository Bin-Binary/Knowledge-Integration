# /components/internal_knowledge/storage/vault_query.py
"""Q2/Q3/Q4 只读查询层：Copy-on-Write 内存快照 + 实例水合 + 拓扑探索 + 注册表检索。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from components.internal_knowledge.schemas.frame import FrameDefinition, FrameRelationType
from components.internal_knowledge.storage import instance_vault, vault_io
from components.internal_knowledge.storage.information_archive import (
    information_path,
    parse_information,
)

Edge = Tuple[str, str]
CONTENTS_TRUNCATION_MARK = "..."
SEE_ALSO_VALUE = FrameRelationType.SEE_ALSO.value
DEFAULT_MAX_CHARS_PER_INFO = 4000
INSTANCE_LINE_SEPARATOR = "\n"


@dataclass(frozen=True)
class VaultIndexSnapshot:
    """不可变只读索引快照：写操作提交后原子切换，读操作全程无锁"""

    frames_by_name: Dict[str, FrameDefinition]
    out_edges: Dict[str, Tuple[Edge, ...]]
    in_edges: Dict[str, Tuple[Edge, ...]]
    frame_index: Dict[str, Dict[str, Any]]


@dataclass(frozen=True)
class FrameTopologyView:
    """Q3 拓扑视图：目标框架完整定义 + 上下游关系明细（含 See also 边界提示）"""

    frame_name: str
    frame: Optional[FrameDefinition]
    upstream: Tuple[Edge, ...]
    downstream: Tuple[Edge, ...]
    see_also: Tuple[str, ...]


def build_snapshot(layout: vault_io.VaultLayout) -> VaultIndexSnapshot:
    """全量扫描 frames/ 构建内存快照：正反向双向邻接表 + 注册表摘要"""
    frames = vault_io.iter_frames(layout.frames_dir)
    frames_by_name = {frame.frame_name: frame for frame in frames}
    out_edges = {
        frame.frame_name: tuple(
            (relation.relation_type.value, relation.target_frame)
            for relation in frame.relations
        )
        for frame in frames
    }
    in_edges: Dict[str, List[Edge]] = {}
    for source, edges in out_edges.items():
        for relation_value, target in edges:
            in_edges.setdefault(target, []).append((relation_value, source))
    index_payload = vault_io.build_index_payload(frames)
    return VaultIndexSnapshot(
        frames_by_name=frames_by_name,
        out_edges=out_edges,
        in_edges={key: tuple(value) for key, value in in_edges.items()},
        frame_index=index_payload["frames"],
    )


def _bfs(adjacency: Dict[str, Tuple[Edge, ...]], start: str, hops: int) -> Tuple[Edge, ...]:
    """指定方向与跳数的 BFS 邻域探索，返回去重后的 (关系类型, 邻接框架) 明细"""
    visited = {start}
    frontier = [start]
    found: List[Edge] = []
    for _ in range(max(hops, 0)):
        next_frontier: List[str] = []
        for node in frontier:
            for relation_value, neighbor in adjacency.get(node, ()):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                found.append((relation_value, neighbor))
                next_frontier.append(neighbor)
        frontier = next_frontier
    return tuple(found)


class VaultQueryLayer:
    """Q2/Q3/Q4 只读算子集合（读快照无锁；写提交后由存储门面调用 refresh 原子切换）"""

    def __init__(self, layout: vault_io.VaultLayout) -> None:
        self._layout = layout
        self._contents_cache: Dict[str, Tuple[float, Any]] = {}
        self._snapshot = build_snapshot(layout)

    @property
    def snapshot(self) -> VaultIndexSnapshot:
        return self._snapshot

    def refresh(self) -> None:
        """写事务提交后原子切换快照（Copy-on-Write）"""
        self._snapshot = build_snapshot(self._layout)

    def list_frames(self, status: Optional[str] = None) -> List[FrameDefinition]:
        """Q1 枚举：按准入状态过滤返回完整框架定义（供二阶准入做跨框架收敛校验）"""
        frames = list(self.snapshot.frames_by_name.values())
        if status is None:
            return frames
        return [frame for frame in frames if frame.status == status]

    def load_contents(
        self, info_ids: Sequence[str], max_chars_per_info: int = DEFAULT_MAX_CHARS_PER_INFO
    ) -> str:
        """Q2：按主键水合逐字事实，拼接结构化卡片，缺失 ID 显式标注"""
        blocks = [
            self._render_info_block(info_id, max_chars_per_info) for info_id in info_ids
        ]
        return "\n\n".join(blocks)

    def _render_info_block(self, info_id: str, max_chars: int) -> str:
        """实例层就绪时从 instances/<source_info_id>.jsonl 水合；否则回落 legacy 信息层"""
        if instance_vault.instance_layer_active(self._layout):
            return self._render_instance_block(info_id, max_chars)
        path = information_path(self._layout.information_dir, info_id)
        if not path.is_file():
            return f"[NOT_FOUND: {info_id}]"
        mtime = path.stat().st_mtime
        cached = self._contents_cache.get(info_id)
        if cached is None or cached[0] != mtime:
            parsed = parse_information(path, info_id)
            cached = (mtime, parsed.information if parsed is not None else "")
            self._contents_cache[info_id] = cached
        body = cached[1]
        if len(body) > max_chars:
            body = body[:max_chars] + CONTENTS_TRUNCATION_MARK
        return f"### Information: {info_id}\n\n{body}"

    def _render_instance_block(self, source_info_id: str, max_chars: int) -> str:
        """渲染单个实例文件：逐字 text_raw 平铺，附带绑定状态与框架归属便于消费"""
        path = vault_io.instance_path(self._layout.instances_dir, source_info_id)
        if not path.is_file():
            return f"[NOT_FOUND: {source_info_id}]"
        mtime = path.stat().st_mtime
        cached = self._contents_cache.get(source_info_id)
        if cached is None or cached[0] != mtime:
            cached = (mtime, instance_vault.read_instances(self._layout, source_info_id))
            self._contents_cache[source_info_id] = cached
        lines = [
            f"- [{record.bind_status.value}] {record.frame_name or '-'} | {record.text_raw}"
            for record in cached[1]
        ]
        body = INSTANCE_LINE_SEPARATOR.join(lines)
        if len(body) > max_chars:
            body = body[:max_chars] + CONTENTS_TRUNCATION_MARK
        return f"### Instance: {source_info_id}\n\n{body}"

    def inspect_frame(
        self,
        frame_name: str,
        direction: Literal["both", "upstream", "downstream"] = "both",
        hops: int = 1,
    ) -> FrameTopologyView:
        """Q3：基于内存双向邻接表执行指定方向与跳数的拓扑探索"""
        snapshot = self._snapshot
        upstream = _bfs(snapshot.out_edges, frame_name, hops) if direction != "downstream" else ()
        downstream = _bfs(snapshot.in_edges, frame_name, hops) if direction != "upstream" else ()
        return FrameTopologyView(
            frame_name=frame_name,
            frame=snapshot.frames_by_name.get(frame_name),
            upstream=upstream,
            downstream=downstream,
            see_also=self._see_also(snapshot, frame_name),
        )

    def _see_also(self, snapshot: VaultIndexSnapshot, frame_name: str) -> Tuple[str, ...]:
        outgoing = [
            neighbor
            for relation_value, neighbor in snapshot.out_edges.get(frame_name, ())
            if relation_value == SEE_ALSO_VALUE
        ]
        incoming = [
            neighbor
            for relation_value, neighbor in snapshot.in_edges.get(frame_name, ())
            if relation_value == SEE_ALSO_VALUE
        ]
        return tuple(dict.fromkeys(outgoing + incoming))

    def search_catalog(
        self, keyword: Optional[str] = None, include_draft: bool = False
    ) -> List[Dict[str, Any]]:
        """Q4：毫秒级过滤内存注册表摘要字典"""
        entries: List[Dict[str, Any]] = []
        for frame_name, summary in self._snapshot.frame_index.items():
            if not include_draft and summary.get("status") != "verified":
                continue
            haystack = f"{frame_name} {summary.get('summary', '')}".casefold()
            if keyword and keyword.casefold() not in haystack:
                continue
            entries.append({"frame_name": frame_name, **summary})
        return sorted(entries, key=lambda entry: entry["frame_name"])