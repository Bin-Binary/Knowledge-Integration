"""场景层契约：框架、框架元素、关系边。关系为出边，内聚于起点框架。"""
from dataclasses import dataclass

from ..errors import SchemaError
from .codec import from_jsonable, to_jsonable
from .enums import FeTier, FrameState, RelationType


@dataclass(frozen=True)
class FrameElement:
    name: str
    definition: str
    tier: FeTier = FeTier.CORE


@dataclass(frozen=True)
class FrameRelation:
    relation_type: RelationType
    target_frame: str
    note: str | None = None


@dataclass(frozen=True)
class FrameDefinition:
    frame_name: str
    definition: str
    frame_elements: tuple[FrameElement, ...]
    lex_units: tuple[str, ...] = ()
    relations: tuple[FrameRelation, ...] = ()
    core_sets: tuple[tuple[str, ...], ...] = ()
    state: FrameState = FrameState.DRAFT
    schema_version: int = 1
    golden_anno_ids: tuple[str, ...] = ()
    source_info_ids: tuple[str, ...] = ()  # 派生只读缓存，由实例层聚合重建
    is_seed: bool = False
    updated_tx: int | None = None

    @property
    def is_lexical(self) -> bool:
        return bool(self.lex_units)

    @property
    def fe_names(self) -> frozenset[str]:
        return frozenset(fe.name for fe in self.frame_elements)

    @property
    def core_fes(self) -> tuple[str, ...]:
        return tuple(fe.name for fe in self.frame_elements if fe.tier is FeTier.CORE)

    def fe(self, name: str) -> FrameElement | None:
        found = [fe for fe in self.frame_elements if fe.name == name]
        return found[0] if found else None

    def to_dict(self) -> dict:
        return to_jsonable(self)

    @classmethod
    def from_dict(cls, data: dict) -> "FrameDefinition":
        return from_jsonable(cls, data)

    def replace(self, **changes) -> "FrameDefinition":
        from dataclasses import replace

        return replace(self, **changes)


def assert_valid_lu_name(lu: str) -> None:
    """词元须为 中文词 或 带合法词性后缀的词目。"""
    stems = {"v", "n", "a", "adv", "prep", "s"}
    body = lu.rsplit(".", 1)
    if len(body) == 2 and body[0] and body[1] in stems:
        return
    if len(body) == 1 and lu and all(ord(ch) > 0x2E7F for ch in lu):
        return
    raise SchemaError(f"非法词元名: {lu!r}")
