"""单步即时校验门：全部为无状态纯函数，输入契约对象，输出 Violation 列表。"""
import re
from typing import Container, Iterable, Mapping, NamedTuple

from .schemas.enums import (
    DAG_RELATION_TYPES,
    FeTier,
    NullInstantiation,
    RelationType,
    SourceKind,
)
from .schemas.frame import FrameDefinition, assert_valid_lu_name
from .schemas.instance import InstanceRecord
from .schemas.spans import slice_text, spans_cross
from .errors import SchemaError


class Violation(NamedTuple):
    gate_id: str
    subject: str
    message: str

    def render(self) -> str:
        return f"{self.gate_id}[{self.subject}] {self.message}"


_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_PLACEHOLDER_RE = re.compile(r"<(?:URL|NUM|ID|TS|PATH|\*)>")
_INNER_BOUNDARY_RE = re.compile(r"[。！？]")
_MD_NOISE = ("```", "##", "**", "|---")


def check_unit(text: str, kind: SourceKind) -> list[Violation]:
    """Stage 0：GATE-0.1 单句闭合 / GATE-0.2 字符洁净。日志行默认一行一单元。"""
    found = []
    body = text.rstrip()
    if kind is SourceKind.DOC and _INNER_BOUNDARY_RE.search(body[:-1]):
        found.append(Violation("GATE-0.1", body[:24], "自然语言单元含多个句子边界"))
    if _CONTROL_RE.search(text):
        found.append(Violation("GATE-0.2", body[:24], "残留控制字符"))
    if _PLACEHOLDER_RE.search(text) or any(mark in text for mark in _MD_NOISE):
        found.append(Violation("GATE-0.2", body[:24], "残留占位符或结构噪声"))
    if not body:
        found.append(Violation("GATE-0.2", "", "空单元"))
    return found


def check_coordinates(keys: Iterable[tuple[int, int]]) -> list[Violation]:
    """Stage 0：GATE-0.3 同批 (line_no, sent_idx) 严格单调递增无断号。"""
    ordered = list(keys)
    if any(a >= b for a, b in zip(ordered, ordered[1:])):
        return [Violation("GATE-0.3", str(ordered[:3]), "单元坐标非严格递增")]
    return []


def check_frame_schema(frame: FrameDefinition) -> list[Violation]:
    """Stage 1：GATE-1.1~1.4，仅看框架自身结构。"""
    found = []
    names = [fe.name for fe in frame.frame_elements]
    if not frame.core_fes:
        found.append(Violation("GATE-1.1", frame.frame_name, "无任何 Core FE"))
    if len(set(names)) != len(names):
        found.append(Violation("GATE-1.1", frame.frame_name, "FE 重名"))
    found += _check_lex_units(frame)
    for core_set in frame.core_sets:
        stray = set(core_set) - set(frame.core_fes)
        if stray or len(core_set) < 2:
            found.append(Violation("GATE-1.3", frame.frame_name, f"CoreSet 非法: {sorted(stray)}"))
    for rel in frame.relations:
        if rel.target_frame == frame.frame_name:
            found.append(Violation("GATE-1.4", frame.frame_name, "关系自环"))
    return found


def _check_lex_units(frame: FrameDefinition) -> list[Violation]:
    found, seen = [], set()
    for lu in frame.lex_units:
        if lu in seen:
            found.append(Violation("GATE-1.2", frame.frame_name, f"词元重复注册 {lu}"))
        seen.add(lu)
        try:
            assert_valid_lu_name(lu)
        except SchemaError as exc:
            found.append(Violation("GATE-1.2", frame.frame_name, str(exc)))
    return found


def check_frame_topology(frame: FrameDefinition, frames: Mapping[str, FrameDefinition]):
    """Stage 4：GATE-4.1 继承完备 / GATE-4.2 时序共父（针对单框架出边）。"""
    found = []
    own_parents = _subframe_parents(frame)
    for rel in frame.relations:
        target = frames.get(rel.target_frame)
        if target is None:
            found.append(Violation("GATE-4.0", frame.frame_name, f"断链 {rel.relation_type} -> {rel.target_frame}"))
            continue
        if rel.relation_type is RelationType.INHERITS_FROM:
            missing = set(target.core_fes) - set(frame.core_fes)
            if missing:
                found.append(Violation("GATE-4.1", frame.frame_name, f"继承覆盖不足 {sorted(missing)}"))
        if rel.relation_type is RelationType.PRECEDES and not own_parents & _subframe_parents(target):
            found.append(Violation("GATE-4.2", frame.frame_name, f"Precedes 与 {target.frame_name} 无共同父节点"))
    return found


def _subframe_parents(frame: FrameDefinition) -> set[str]:
    return {r.target_frame for r in frame.relations if r.relation_type is RelationType.SUBFRAME_OF}


def check_acyclic(frames: Mapping[str, FrameDefinition]) -> list[Violation]:
    """Stage 4：继承/子框架/视角图无环（GATE-4.1）；Precedes 图无环（GATE-4.2）。"""
    found = []
    for gate_id, types in (("GATE-4.1", DAG_RELATION_TYPES), ("GATE-4.2", frozenset({RelationType.PRECEDES}))):
        edges = {name: {r.target_frame for r in f.relations if r.relation_type in types} for name, f in frames.items()}
        if _has_cycle(edges):
            found.append(Violation(gate_id, "graph", f"{[t.value for t in types]} 关系存在有向环"))
    return found


def _has_cycle(edges: Mapping[str, set[str]]) -> bool:
    done, state = set(), {}

    def visit(node: str) -> bool:
        if state.get(node) == 1:
            return True
        if node in done or node not in edges:
            return False
        state[node] = 1
        cyclic = any(visit(nxt) for nxt in edges[node])
        state[node] = 0
        done.add(node)
        return cyclic

    return any(visit(node) for node in edges)


def closure_missing(record: InstanceRecord, frame: FrameDefinition) -> tuple[str, ...]:
    """GATE-2.2：显性 ∪ NI ∪ CoreSet 豁免 必须覆盖全部 Core FE。"""
    covered = record.explicit_fes | set(record.null_fes())
    missing = []
    for fe in frame.core_fes:
        if fe in covered:
            continue
        exempt = any(fe in cs and cs & covered for cs in frame.core_sets)
        if not exempt:
            missing.append(fe)
    return tuple(missing)


def check_annotation(
    record: InstanceRecord, frame: FrameDefinition, verified_sent_keys: Container[tuple[int, int]]
) -> list[Violation]:
    """Stage 2：GATE-2.0 目标绑定 / 2.1 版本 / 2.2 闭合 / 2.3 跨度 / 2.4 DNI 锚点。

    外围槽位显性重复也在此拦截。
    """
    found = []
    key = record.anno_id
    if record.target is None or record.target.lu not in frame.lex_units:
        found.append(Violation("GATE-2.0", key, "目标词未绑定到该框架的词元"))
    if record.schema_version != frame.schema_version:
        found.append(Violation("GATE-2.1", key, f"schema_version {record.schema_version} != {frame.schema_version}"))
    found += _check_slots(record, frame)
    fe_counts = [label.fe for label in record.labels]
    if len(set(fe_counts)) != len(fe_counts):
        found.append(Violation("GATE-2.2", key, "同一槽位多次显性标注"))
    found += _check_spans(record)
    for null in record.nulls:
        if null.kind is NullInstantiation.DNI and null.ref not in verified_sent_keys:
            found.append(Violation("GATE-2.4", key, f"DNI 锚点 {null.ref} 未指向已 VERIFIED 的前置句"))
    return found


def _check_slots(record: InstanceRecord, frame: FrameDefinition) -> list[Violation]:
    found, key = [], record.anno_id
    missing = closure_missing(record, frame)
    if missing:
        found.append(Violation("GATE-2.2", key, f"核心槽位未闭合: {missing}"))
    stray = record.explicit_fes - frame.fe_names
    if stray:
        found.append(Violation("GATE-2.2", key, f"未定义槽位 {sorted(stray)}"))
    nulls = record.null_fes()
    for fe_name, null in nulls.items():
        fe = frame.fe(fe_name)
        if fe is None:
            found.append(Violation("GATE-2.2", key, f"NI 指向未定义槽位 {fe_name}"))
        elif fe.tier is not FeTier.CORE:
            found.append(Violation("GATE-2.2", key, f"外围槽位 {fe_name} 严禁打 NI"))
        if fe_name in record.explicit_fes:
            found.append(Violation("GATE-2.2", key, f"{fe_name} 既显性又零实例化"))
    return found


def _check_spans(record: InstanceRecord) -> list[Violation]:
    found = []
    spans = ([record.target] if record.target else []) + list(record.labels)
    for label in spans:
        if label.end > len(record.text_raw) or label.text != slice_text(record.text_raw, label.spans):
            found.append(Violation("GATE-2.3", record.anno_id, f"跨度与原文不符 {label.text!r}"))
    for i, left in enumerate(spans):
        for right in spans[i + 1 :]:
            if spans_cross(left, right):
                found.append(Violation("GATE-2.3", record.anno_id, f"跨度交叉 {left.text!r} / {right.text!r}"))
    return found


def span_signature(record: InstanceRecord) -> tuple:
    """回归基线：显性跨度的不可变签名，用于 GATE-4.4 零偏移断言。"""
    labels = ([record.target] if record.target else []) + list(record.labels)
    return tuple((label.spans, label.text) for label in labels)


def check_golden(records: Iterable[InstanceRecord], frame: FrameDefinition) -> list[Violation]:
    """Stage 4：GATE-4.4 黄金集 Core 闭合率必须 100%。"""
    return [
        Violation("GATE-4.4", record.anno_id, f"闭合退化 {closure_missing(record, frame)}")
        for record in records
        if closure_missing(record, frame)
    ]
