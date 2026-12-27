"""读侧不可变快照：框架注册表、双向邻接表、词元倒排索引。Copy-on-Write，读操作全程无锁。"""
from pathlib import Path
from types import MappingProxyType

from ..config import EngineConfig
from ..schemas.enums import FrameState, RelationType
from ..schemas.frame import FrameDefinition
from ..storage.frame_store import FrameStore
from ..storage.json_io import read_json
from ..storage.layout import VaultLayout
from .lemmatizer import resolve_lemmatizer

LU_POS_SUFFIXES = (".v", ".n", ".a", ".adv", ".prep", ".s")


class VaultSnapshot:
    """一次加载后的只读视图；reload() 整体换新，旧引用保持自洽。"""

    def __init__(self, frames: dict[str, FrameDefinition], config: EngineConfig):
        self.frames = MappingProxyType(dict(frames))
        self.config = config
        self.alias_map = MappingProxyType(dict(config.alias_map))
        self.lemmatizer = resolve_lemmatizer(config.lemmatizer)
        self.lu_stems: dict[str, set] = {}  # 英文词目 ➔ {(lu, frame_name)}
        self.zh_lus: list[tuple[str, str]] = []  # 无词性后缀的中文词元
        self.out_edges: dict[str, list] = {name: [] for name in frames}
        self.in_edges: dict[str, list] = {name: [] for name in frames}
        for frame in frames.values():
            self._index_lus(frame)
            self._index_edges(frame)

    @classmethod
    def load(cls, root, config: EngineConfig) -> "VaultSnapshot":
        layout = VaultLayout(Path(root))
        frames = FrameStore(layout).read_all()
        snapshot = cls(frames, config)
        snapshot.alias_map = MappingProxyType({**dict(config.alias_map), **read_json(layout.root / "alias_map.json", {})})
        return snapshot

    def _index_lus(self, frame: FrameDefinition) -> None:
        for lu in frame.lex_units:
            stem, _, pos = lu.rpartition(".")
            if f".{pos}" in LU_POS_SUFFIXES and stem:
                self.lu_stems.setdefault(stem, set()).add((lu, frame.frame_name))
            else:
                self.zh_lus.append((lu, frame.frame_name))

    def _index_edges(self, frame: FrameDefinition) -> None:
        for rel in frame.relations:
            self.out_edges[frame.frame_name].append((rel.relation_type, rel.target_frame))
            if rel.target_frame in self.in_edges:
                self.in_edges[rel.target_frame].append((rel.relation_type, frame.frame_name))

    def visible(self, include_draft: bool = False) -> frozenset[str]:
        """可激活框架：ACTIVE；锁态与废弃恒不可见；草稿仅显式开启。"""
        allowed = {FrameState.ACTIVE} | ({FrameState.DRAFT} if include_draft else set())
        return frozenset(n for n, f in self.frames.items() if f.state in allowed)

    def inherits_from(self, frame_name: str) -> set[str]:
        return {t for kind, t in self.out_edges.get(frame_name, ()) if kind is RelationType.INHERITS_FROM}
