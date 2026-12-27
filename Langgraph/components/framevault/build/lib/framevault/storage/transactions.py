"""Stage 4 事务级回填：加锁 ➔ 快照 ➔ 原地重构 ➔ 拓扑门禁 ➔回填 ➔ 黄金回归 ➔ 提交/回滚。"""
from typing import Callable, NamedTuple

from ..errors import FrameLockedError, InsufficientGoldenError
from ..gates import (
    Violation, check_acyclic, check_annotation, check_frame_schema, check_frame_topology,
    check_golden, closure_missing, span_signature,
)
from ..projections import load_anno_index
from ..schemas.enums import BindStatus, FrameState, NullInstantiation
from ..schemas.frame import FrameDefinition
from ..schemas.instance import InstanceRecord, NullFe
from .layout import ANNO_INDEX

Mutator = Callable[[FrameDefinition], FrameDefinition]
Indexed = tuple[str, InstanceRecord]  # (source_info_id, record)


class TxReport(NamedTuple):
    tx_seq: int
    frame_name: str
    schema_version: int
    committed: bool
    violations: list
    backfilled: int = 0
    rejected: int = 0

    @property
    def rolled_back(self) -> bool:
        return not self.committed


def load_records(batches, index: dict, anno_ids) -> list[Indexed]:
    """经 anno_index 定位记录；索引缺失时显式跳过（由 verify_integrity 报 C3）。"""
    found = []
    for anno_id in sorted(set(anno_ids)):
        entry = index.get(anno_id)
        record = batches.find(entry["source_info_id"], anno_id) if entry else None
        if record:
            found.append((entry["source_info_id"], record))
    return found


def mutate_frame(writer, frame_name: str, mutate: Mutator) -> TxReport:
    """原地重构事务。任何门禁失败即从快照原子回滚并释放状态锁。"""
    with writer.lock.exclusive():
        tx_seq = writer.lock.next_tx()
        frame = writer.frames.require(frame_name)
        if frame.state is not FrameState.ACTIVE:
            raise FrameLockedError(f"仅 ACTIVE 框架可原地修改，当前 {frame.state}")
        index = load_anno_index(writer.layout.publish(ANNO_INDEX))
        related = [k for k, v in index.items() if v["frame_name"] == frame_name]
        records = load_records(writer.batches, index, related + list(frame.golden_anno_ids))
        golden = [r for _, r in records if r.anno_id in frame.golden_anno_ids]
        need = writer.config.writer.min_golden_for_mutation
        if len(golden) < need:
            raise InsufficientGoldenError(frame_name, len(golden), need)
        report = _transact(writer, tx_seq, frame, mutate, records, golden)
    writer.rebuild_projections()
    return report


def _transact(writer, tx_seq, frame, mutate, records, golden) -> TxReport:
    writer.frames.write(frame.replace(state=FrameState.MUTATING))
    writer.frames.write_snapshot(frame, records, tx_seq)
    before = {r.anno_id: (sid, r) for sid, r in records}
    report = TxReport(tx_seq, frame.frame_name, frame.schema_version + 1, False, [])
    try:
        draft = mutate(frame).replace(state=FrameState.MUTATING, schema_version=report.schema_version)
        report = _run(writer, tx_seq, draft, before, golden, report)
    except BaseException:
        _restore(writer, frame, before.values())
        raise
    if report.rolled_back:
        _restore(writer, frame, before.values())
    return report


def _run(writer, tx_seq, draft, before, golden, report) -> TxReport:
    others = {n: f for n, f in writer.frames.read_all().items() if n != draft.frame_name}
    graph = {**others, draft.frame_name: draft}
    violations = check_frame_schema(draft) + check_frame_topology(draft, others) + check_acyclic(graph)
    if violations:
        return report._replace(violations=violations)
    writer.frames.write(draft.replace(state=FrameState.BACKFILLING))
    after, rejected = _backfill(writer, draft, before)
    violations = _regression(draft, after, golden) + _shifted(before, after)
    if violations:
        return report._replace(violations=violations, backfilled=len(after), rejected=rejected)
    writer.frames.write(draft.replace(state=FrameState.ACTIVE, updated_tx=tx_seq))
    return report._replace(committed=True, backfilled=len(after), rejected=rejected)


def _backfill(writer, draft, before) -> tuple[dict, int]:
    """增量回填：新增 Core FE 按策略补打 INI；全量重跑 GATE-2，失败转 Rejected。"""
    policy = writer.config.writer.mutation_backfill
    after, rejected, touched = {}, 0, {}
    for anno_id, (sid, old) in before.items():
        new = _rebind(old, draft, policy)
        found = check_annotation(new, draft, writer.verified_keys(sid))
        rejected += bool(found)
        after[anno_id] = new.replace(bind_status=_status(old, found), reject_reason=found[0].render() if found else None)
        touched.setdefault(sid, []).append(after[anno_id])
    for sid, news in touched.items():
        replace_in_batch(writer.batches, sid, news)
    return after, rejected


def _status(old, found) -> BindStatus:
    if found:
        return BindStatus.REJECTED
    return BindStatus.VERIFIED if old.bind_status is not BindStatus.CREATED else old.bind_status


def _rebind(old, draft, policy) -> InstanceRecord:
    new = old.replace(schema_version=draft.schema_version)
    if policy != "ini" or old.bind_status is not BindStatus.VERIFIED:
        return new
    return new.replace(nulls=old.nulls + tuple(
        NullFe(fe, NullInstantiation.INI) for fe in closure_missing(new, draft)
    ))


def replace_in_batch(batches, sid, news) -> None:
    """按 anno_id 局部替换后整文件原子换入（JSONL 不支持原地改行）。"""
    latest = {r.anno_id: r for r in batches.read(sid)}
    latest.update({r.anno_id: r for r in news})
    batches.write(sid, latest.values())


def _regression(draft, after, golden) -> list:
    """GATE-4.4：黄金集闭合率必须 100%，且黄金记录不得降级为 Rejected。"""
    kept = [after[r.anno_id] for r in golden if r.anno_id in after]
    found = check_golden(kept, draft)
    found += [
        Violation("GATE-4.4", r.anno_id, "黄金记录回填后未通过 GATE-2")
        for r in kept
        if after[r.anno_id].bind_status is not BindStatus.VERIFIED
    ]
    return found


def _shifted(before, after) -> list:
    return [
        Violation("GATE-4.4", anno_id, "历史显性 Span 边界偏移")
        for anno_id, (_, old) in before.items()
        if old.is_golden and span_signature(old) != span_signature(after[anno_id])
    ]


def _restore(writer, frame, records) -> None:
    for sid, old in records:
        replace_in_batch(writer.batches, sid, [old])
    writer.frames.write(frame)
