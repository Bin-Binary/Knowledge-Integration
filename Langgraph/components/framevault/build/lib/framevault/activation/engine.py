"""读侧门面（在线）：一阶静态认知前缀激活（零 LLM）➔ 二阶逐字事实惰性水合。全程无锁。"""
from collections import deque
from pathlib import Path
from typing import Iterable, NamedTuple

from ..config import EngineConfig, with_config
from ..schemas.enums import DIFFUSION_TYPES, FeTier, FrameState
from ..schemas.frame import FrameDefinition
from ..storage.batch_store import BatchStore
from ..storage.layout import VaultLayout
from .normalizer import split_identifier
from .scoring import Candidate, converge, score_frames
from .snapshot import VaultSnapshot

DIRECTIONS = ("both", "up", "down")


class FrameView(NamedTuple):
    frame_name: str
    score: float
    definition: str
    core_fes: tuple
    peripheral_fes: tuple
    relations: tuple
    source_info_ids: tuple

    @classmethod
    def of(cls, frame: FrameDefinition, score: float) -> "FrameView":
        def tier(wanted):
            return tuple((fe.name, fe.definition) for fe in frame.frame_elements if fe.tier is wanted)

        return cls(frame.frame_name, score, frame.definition, tier(FeTier.CORE), tier(FeTier.PERIPHERAL),
                   tuple(f"{r.relation_type.value} {r.target_frame}" for r in frame.relations), frame.source_info_ids)


class ActivationResult(NamedTuple):
    query: str
    tokens: tuple
    entry_frames: tuple
    frames: tuple
    handles: dict
    via_vector: bool

    @property
    def empty(self) -> bool:
        return not self.frames


class FrameTopologyView(NamedTuple):
    frame: FrameDefinition | None
    upstream: tuple  # 入边：(关系类型, 来源框架)
    downstream: tuple  # 出边：(关系类型, 目标框架)


class FrameSummary(NamedTuple):
    frame_name: str
    definition: str
    state: FrameState
    lex_units: tuple


class KnowledgeBaseReader:
    """读侧唯一入口。只消费写侧原子换入的文件，绝不写盘、绝不取锁。"""

    def __init__(self, root, config: EngineConfig | None = None, vector_index=None):
        self.config = with_config(config)
        self.layout = VaultLayout(Path(root))
        self.batches = BatchStore(self.layout)
        self._vector = vector_index  # 可选向量兜底：similar(query) -> [(frame_name, 余弦相似度)]
        self._snapshot = VaultSnapshot.load(self.layout.root, self.config)

    @property
    def snapshot(self) -> VaultSnapshot:
        return self._snapshot

    def reload(self) -> VaultSnapshot:
        """Copy-on-Write：整体构建新快照后一次换入，进行中的读操作仍持有旧快照。"""
        self._snapshot = VaultSnapshot.load(self.layout.root, self.config)
        return self._snapshot

    def activate_prefix(self, query: str, max_hops: int | None = None, include_draft: bool = False) -> ActivationResult:
        """Q1：标识符拆分 ➔ 别名归一 ➔ 双轨确定性匹配 ➔ 门控/四步收敛 ➔ 向量兜底 ➔ BFS 扩散。"""
        snapshot = self._snapshot
        visible = snapshot.visible(include_draft)
        tokens = split_identifier(query)
        scored = [c for c in score_frames(query, tokens, snapshot, self.config.score) if c.frame_name in visible]
        entries = converge(scored, snapshot, self.config.score)
        via_vector = False
        if not entries and self._vector:
            candidates = [Candidate(n, s) for n, s in self._vector.similar(query) if n in visible]
            entries = converge(candidates, snapshot, self.config.score)
            via_vector = True
        hops = self.config.max_hops if max_hops is None else max_hops
        frames = diffuse(snapshot, [c.frame_name for c in entries], hops, visible)
        scores = {c.frame_name: c.score for c in entries}
        views = tuple(FrameView.of(frame, scores.get(name, 0.0)) for name, frame in frames)
        return ActivationResult(query, tokens, tuple(scores), views, collect_handles(frames), via_vector)

    def render(self, result: ActivationResult) -> str:
        """编译静态认知前缀：只含索引（定义 + 槽位 + 关系 + 证据句柄），不含证据正文。"""
        lines = [f"# 认知前缀: {result.query!r}"]
        for view in result.frames:
            role = "入口" if view.frame_name in result.entry_frames else "扩散"
            lines.append(f"[{role} {view.frame_name} | {view.score:.2f}] {view.definition}")
            lines.append("    核心: " + (" / ".join(f"{n}({d})" for n, d in view.core_fes) or "-"))
            lines += [f"    外围: {n}" for n, _ in view.peripheral_fes]
            lines += [f"    -> {rel}" for rel in view.relations]
            lines.append("    证据: " + (", ".join(view.source_info_ids) or "-"))
        return "\n".join(lines) if len(lines) > 1 else "（空激活：无相关框架）"

    def load_contents(self, handles: Iterable[str], max_chars_per_info: int | None = None) -> str:
        """Q2：按句柄水合逐字事实；缺失句柄显式标注 [NOT_FOUND]，不静默吞掉。"""
        budget = self.config.max_chars_per_info if max_chars_per_info is None else max_chars_per_info
        return "\n".join(self._hydrate(sid, budget) for sid in dict.fromkeys(handles))

    def _hydrate(self, source_info_id: str, budget: int) -> str:
        if not self.batches.exists(source_info_id):
            return f"[NOT_FOUND] {source_info_id}"
        lines, used = [], 0
        for record in self.batches.read(source_info_id):
            if used >= budget:
                lines.append("…（已截断）")
                break
            tag = record.frame_name or "-"
            version = record.schema_version or "-"
            line = f"{source_info_id}:{record.line_no}.{record.sent_idx} [{record.bind_status.value}|v{version}|{tag}] {record.text_raw}"
            lines.append(line)
            used += len(line)
        return "\n".join(lines)

    def inspect_frame(self, frame_name: str, direction: str = "both") -> FrameTopologyView:
        """Q3：内存双向邻接表上取谱系。入边仅作展示，严禁沿入边向下扩散。"""
        if direction not in DIRECTIONS:
            raise ValueError(f"direction 须为 {DIRECTIONS}")
        snapshot = self._snapshot
        upstream = snapshot.in_edges.get(frame_name, ()) if direction != "down" else ()
        downstream = snapshot.out_edges.get(frame_name, ()) if direction != "up" else ()
        return FrameTopologyView(snapshot.frames.get(frame_name), tuple(upstream), tuple(downstream))

    def search_catalog(self, keyword: str | None = None) -> list[FrameSummary]:
        """Q4：毫秒级扫描内存注册表。"""
        needle = (keyword or "").lower()
        found = []
        for frame in self._snapshot.frames.values():
            haystack = " ".join((frame.frame_name, frame.definition, *frame.lex_units)).lower()
            if not needle or needle in haystack:
                found.append(FrameSummary(frame.frame_name, frame.definition, frame.state, frame.lex_units))
        return sorted(found, key=lambda f: f.frame_name)


def diffuse(snapshot: VaultSnapshot, entries: list, hops: int, visible) -> list:
    """沿正向出边白名单（排除 See also）BFS；不沿入边扩散，防邻域爆炸。"""
    order, seen, queue = [], set(), deque((name, 0) for name in entries)
    while queue:
        name, depth = queue.popleft()
        if name in seen:
            continue
        seen.add(name)
        frame = snapshot.frames.get(name)
        if frame is None or name not in visible:
            continue
        order.append((name, frame))
        if depth < hops:
            queue.extend((t, depth + 1) for kind, t in snapshot.out_edges[name] if kind in DIFFUSION_TYPES)
    return order


def collect_handles(frames: list) -> dict:
    handles: dict[str, list[str]] = {}
    for name, frame in frames:
        for sid in frame.source_info_ids:
            handles.setdefault(sid, []).append(name)
    return {sid: tuple(names) for sid, names in sorted(handles.items())}
