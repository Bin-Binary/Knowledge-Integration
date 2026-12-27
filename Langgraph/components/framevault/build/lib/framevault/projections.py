"""派生投影：实例层 ➔ 链接层代表样本 / 反向索引 / 全局注册表。确定性、可全量重建。"""
import re
from typing import Iterable, Iterator, Mapping

from .schemas.enums import BindStatus, FrameState
from .schemas.frame import FrameDefinition
from .schemas.instance import InstanceRecord
from .schemas.lex_unit import BoundFrame, LabelValue, LexAnnotation, LexUnitDefinition
from .storage.json_io import read_json

Pair = tuple[str, str]  # (lu, frame_name)
Sample = tuple[str, InstanceRecord]  # (source_info_id, record)

_PLACEHOLDER_RE = re.compile(
    r"https?://\S+|www\.\S+"
    r"|\d{4}-\d{2}-\d{2}[T ][0-2]\d:[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\b\d+(?:\.\d+)*\b"
)
def _classify(match: re.Match) -> str:
    text = match.group(0)
    if text[:4] == "http" or text[:4] == "www.":
        return "URL"
    return "TS" if "-" in text[:5] else "NUM"


def generalize(text: str) -> str:
    """替换式泛化：URL / 时间戳 / 数字 ➔ 占位符。只用于链接层投影。"""
    return _PLACEHOLDER_RE.sub(lambda m: f"<{_classify(m)}>", text)


def fold_template(record: InstanceRecord) -> tuple[str, list[LabelValue]]:
    """逐字原文确定性折叠：显性 FE 槽位值与通用变量 ➔ 占位符。嵌套槽位只取值不替换。"""
    out, values, cursor = [], [], 0
    spans = sorted(((s, e, label) for label in record.labels for s, e in label.spans), key=lambda x: x[0])
    for start, end, label in spans:
        out.append(generalize(record.text_raw[cursor:start]))
        piece = record.text_raw[start:end]
        out.append(generalize(piece) if _PLACEHOLDER_RE.fullmatch(piece) else "<*>")
        cursor = max(cursor, end)
        values.append(LabelValue(label.fe, label.text))
    out.append(generalize(record.text_raw[cursor:]))
    return "".join(out), values


def index_entry(source_info_id: str, record: InstanceRecord) -> dict:
    return {
        "lu": record.lu,
        "source_info_id": source_info_id,
        "line_no": record.line_no,
        "sent_idx": record.sent_idx,
        "frame_name": record.frame_name,
    }


def verified_samples(records: Iterable[Sample]) -> dict[Pair, list[Sample]]:
    """只聚合 Verified 记录；拒绝/未回填的记录不进入任何投影。"""
    grouped: dict[Pair, list[Sample]] = {}
    for source_info_id, record in records:
        if record.bind_status is BindStatus.VERIFIED and record.lu and record.frame_name:
            grouped.setdefault((record.lu, record.frame_name), []).append((source_info_id, record))
    return grouped


def build_lex_unit(
    lu: str, frames: Mapping[str, FrameDefinition], samples: Mapping[Pair, list[Sample]], max_annotations: int
):
    bound = []
    annotations = []
    for (unit, frame_name), items in sorted(samples.items()):
        if unit != lu:
            continue
        frame = frames.get(frame_name)
        if frame is None or frame.state is not FrameState.ACTIVE:  # 草稿/废弃框架不进投影
            continue
        bound.append(BoundFrame(frame_name, tuple(fe.name for fe in frame.frame_elements), len(items)))
        annotations += [
            _to_annotation(sid, record, items) for sid, record in
            sorted(items, key=lambda s: (-s[1].weight, s[1].anno_id))[:max_annotations]
        ]
    return LexUnitDefinition(lu, tuple(bound), tuple(annotations))


def _to_annotation(source_info_id: str, record: InstanceRecord, _items) -> LexAnnotation:
    text, values = fold_template(record)
    return LexAnnotation(
        record.anno_id, source_info_id, record.line_no, record.sent_idx,
        record.frame_name, text, record.target.text if record.target else "", tuple(values),
    )


def build_anno_index(records: Iterable[Sample]) -> dict[str, dict]:
    return {record.anno_id: index_entry(sid, record) for sid, record in records if record.lu}


def build_frame_index(frames: Mapping[str, FrameDefinition]) -> list[dict]:
    return [
        {
            "frame_name": f.frame_name, "definition": f.definition, "is_lexical": f.is_lexical,
            "state": f.state.value, "schema_version": f.schema_version, "lex_units": list(f.lex_units),
        }
        for f in sorted(frames.values(), key=lambda f: f.frame_name)
    ]


def load_anno_index(path) -> dict[str, dict]:
    return read_json(path, {})


def load_frame_index(path) -> list[dict]:
    return read_json(path, [])


def lex_unit_names(frames: Mapping[str, FrameDefinition]) -> Iterator[str]:
    for frame in frames.values():
        if frame.state is FrameState.ACTIVE:
            yield from frame.lex_units
