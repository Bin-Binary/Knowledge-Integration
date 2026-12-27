"""链接层契约：lex_units/<lu>.json，纯派生投影，禁止手工编辑。"""
from dataclasses import dataclass

from .codec import from_jsonable, to_jsonable


@dataclass(frozen=True)
class BoundFrame:
    frame_name: str
    allowed_fes: tuple[str, ...]
    total_annotated: int = 0


@dataclass(frozen=True)
class LabelValue:
    fe: str
    value: str


@dataclass(frozen=True)
class LexAnnotation:
    """模板化代表样本：占位符只允许出现在这里，严禁出现在实例层（I2）。"""

    anno_id: str
    source_info_id: str
    line_no: int
    sent_idx: int
    frame_name: str
    text: str
    target: str
    labels: tuple[LabelValue, ...]


@dataclass(frozen=True)
class LexUnitDefinition:
    name: str
    bound_frames: tuple[BoundFrame, ...]
    annotations: tuple[LexAnnotation, ...]
    derived_from: str = "instances"

    def to_dict(self) -> dict:
        return to_jsonable(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LexUnitDefinition":
        return from_jsonable(cls, data)
