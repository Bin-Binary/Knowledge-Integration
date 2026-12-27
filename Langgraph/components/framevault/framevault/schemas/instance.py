"""实例层契约：逐字事实源（一行一条标注槽位）与 Stage 0 投料单元。"""
from dataclasses import dataclass, replace

from ..errors import SchemaError
from .codec import from_jsonable, to_jsonable
from .enums import BindStatus, NullInstantiation, SourceKind
from .spans import FeLabel, SpanLabel, TargetLabel


@dataclass(frozen=True)
class RawUnit:
    """切分完成的最小单元：日志行或自然语言单句。"""

    text: str
    line_no: int
    sent_idx: int = 0
    template_id: str | None = None
    freq: int = 1
    weight: float = 1.0


@dataclass(frozen=True)
class NullFe:
    """零实例化核心论元；DNI 必须带指代锚点 (line_no, sent_idx)。"""

    fe: str
    kind: NullInstantiation
    ref: tuple[int, int] | None = None


@dataclass(frozen=True)
class InstanceRecord:
    anno_id: str
    text_raw: str
    line_no: int
    sent_idx: int = 0
    kind: SourceKind = SourceKind.LOG
    lu: str | None = None
    frame_name: str | None = None
    bind_status: BindStatus = BindStatus.CREATED
    schema_version: int | None = None
    target: TargetLabel | None = None
    labels: tuple[FeLabel, ...] = ()
    nulls: tuple[NullFe, ...] = ()
    reject_reason: str | None = None
    template_id: str | None = None
    freq: int = 1
    weight: float = 1.0
    is_golden: bool = False
    tx_seq: int | None = None  # 最近一次写入的事务号，供审计

    def __post_init__(self):
        if not self.text_raw:
            raise SchemaError("text_raw 不能为空")

    @property
    def sent_key(self) -> tuple[int, int]:
        return (self.line_no, self.sent_idx)

    @property
    def explicit_fes(self) -> frozenset[str]:
        return frozenset(label.fe for label in self.labels)

    def null_fes(self) -> dict[str, NullFe]:
        return {null.fe: null for null in self.nulls}

    def replace(self, **changes) -> "InstanceRecord":
        return replace(self, **changes)

    def to_dict(self) -> dict:
        return to_jsonable(self)

    @classmethod
    def from_dict(cls, data: dict) -> "InstanceRecord":
        return from_jsonable(cls, data)


def all_spans(record: InstanceRecord) -> list[SpanLabel]:
    return ([record.target] if record.target else []) + list(record.labels)


@dataclass(frozen=True)
class AnnotationDraft:
    """Stage 2 输入：一句一目标的半实例化任务，消歧后由标注方填充。"""

    source_info_id: str
    line_no: int
    sent_idx: int
    target: TargetLabel
    frame_name: str
    labels: tuple[FeLabel, ...] = ()
    nulls: tuple[NullFe, ...] = ()


@dataclass(frozen=True)
class SourceMeta:
    """批次元数据：只记来源指纹，原始投料不落盘。"""

    source_info_id: str
    source_uri: str
    raw_sha256: str
    kind: SourceKind
    unit_count: int
    landed_tx: int
