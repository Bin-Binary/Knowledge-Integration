"""字符偏移跨度。左闭右开，支持非连续多段（勾勒…出 / roll ... back）。"""
from dataclasses import dataclass, fields

Span = tuple[int, int]
_DISCONTIGUOUS_GAP = " ..."


@dataclass(frozen=True)
class SpanLabel:
    spans: tuple[Span, ...]
    text: str

    def __post_init__(self):
        if not self.spans:
            raise ValueError("spans 不能为空")
        cursor = 0
        for start, end in self.spans:
            if start < cursor or end <= start:
                raise ValueError(f"非法跨度 {(start, end)}，须递增且 start < end")
            cursor = end
        if not self.text:
            raise ValueError("span text 不能为空")

    @property
    def start(self) -> int:
        return self.spans[0][0]

    @property
    def end(self) -> int:
        return self.spans[-1][1]

    def to_dict(self) -> dict:
        extra = {f.name: getattr(self, f.name) for f in fields(self)[2:]}
        return {"spans": [list(span) for span in self.spans], "text": self.text, **extra}

    @classmethod
    def from_dict(cls, data: dict) -> "SpanLabel":
        spans = tuple((int(start), int(end)) for start, end in data["spans"])
        extra = {f.name: data[f.name] for f in fields(cls)[2:]}
        return cls(spans, data["text"], **extra)


@dataclass(frozen=True)
class FeLabel(SpanLabel):
    """框架元素层跨度。"""

    fe: str


@dataclass(frozen=True)
class TargetLabel(SpanLabel):
    """触发词层跨度。"""

    lu: str


def slice_text(text_raw: str, spans) -> str:
    """从逐字原文按跨度切出文本；非连续段以 " ..." 连接。"""
    return _DISCONTIGUOUS_GAP.join(text_raw[start:end] for start, end in spans)


def make_label(cls, text_raw: str, spans, tag: str) -> SpanLabel:
    """由原文与跨度构造带标签的跨度，文本确定性派生，调用方无需手写。"""
    return cls(tuple((int(start), int(end)) for start, end in spans), slice_text(text_raw, spans), tag)


def spans_cross(left: SpanLabel, right: SpanLabel) -> bool:
    """部分交叉判定：既不相离，也不是完全包含（嵌套合法，交叉非法）。"""
    return (left.start < right.start < left.end < right.end) or (
        right.start < left.start < right.end < left.end
    )
