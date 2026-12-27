"""写侧门面（离线）：投料、Stage 2 标注、黄金集。全部写操作经 VaultLock 串行化。"""
from pathlib import Path
from typing import Iterable, NamedTuple

from .config import EngineConfig, with_config
from .errors import DuplicateTargetError, FrameLockedError, GateViolationError
from .gates import Violation, check_annotation, check_coordinates, check_unit
from .ids import bound_anno_id, compute_source_id, raw_sha256, unit_anno_id
from .integrity import verify_integrity
from .projections import build_lex_unit, index_entry, load_anno_index, verified_samples
from .schemas.enums import BindStatus, FrameState, LOCKED_STATES, SourceKind
from .schemas.frame import FrameDefinition
from .schemas.instance import AnnotationDraft, InstanceRecord, RawUnit, SourceMeta
from .storage.batch_store import BatchStore
from .storage.frame_store import FrameStore
from .storage.frame_ops import delete_frame, deprecate_frame, submit_frame
from .storage.json_io import write_json_atomic
from .storage.layout import ANNO_INDEX, VaultLayout
from .storage.lock import open_lock
from .storage.rebuild import ProjectionReport, rebuild_projections


class LandReport(NamedTuple):
    source_info_id: str
    landed: int
    skipped: int
    rejected: int


class VaultStats(NamedTuple):
    units: int
    verified: int
    rejected: int
    per_frame: dict
    overloaded: list


class KnowledgeBaseWriter:
    """写侧唯一入口。读侧不得持有本对象。"""

    submit_frame = submit_frame
    deprecate_frame = deprecate_frame
    delete_frame = delete_frame

    def __init__(self, root, config: EngineConfig | None = None, seed_loader=None):
        self.config = with_config(config)
        self.layout = VaultLayout(Path(root), create=True)
        self.frames = FrameStore(self.layout)
        self.batches = BatchStore(self.layout)
        self.lock = open_lock(self.layout.root)
        self._seed_loader = seed_loader

    def verified_keys(self, source_info_id: str) -> set:
        """已 VERIFIED 的句坐标集合：DNI 锚点合法性的判定依据。"""
        return {r.sent_key for r in self.batches.read(source_info_id) if r.bind_status is BindStatus.VERIFIED}

    def land_batch(
        self, units: Iterable[RawUnit], source_uri: str = "", raw_body: str = "",
        kind: SourceKind = SourceKind.LOG, source_info_id: str | None = None,
    ) -> LandReport:
        """Stage 0 投料：清洗后语料按批落为 Created 单元；同批重跑幂等。"""
        units = list(units)
        with self.lock.transaction() as tx_seq:
            sid = source_info_id or compute_source_id("\n".join(u.text for u in units))
            return self._land(sid, units, self.batches.read(sid), kind, source_uri, raw_body, tx_seq)

    def _land(self, sid, units, existing, kind, source_uri, raw_body, tx_seq) -> LandReport:
        violations = check_coordinates((u.line_no, u.sent_idx) for u in units)
        if violations:
            raise GateViolationError(violations)
        old_meta = self.batches.read_meta(sid)
        kind = old_meta.kind if old_meta else kind
        taken = {r.sent_key for r in existing}
        fresh, dead, skipped = [], [], 0
        for unit in units:
            found = check_unit(unit.text, kind)
            if found:
                dead.append({"text": unit.text, "line_no": unit.line_no, "sent_idx": unit.sent_idx,
                             "violations": [v.render() for v in found]})
            elif (unit.line_no, unit.sent_idx) in taken:
                skipped += 1
            else:
                fresh.append(InstanceRecord(unit_anno_id(sid, unit.line_no, unit.sent_idx), unit.text,
                                           unit.line_no, unit.sent_idx, kind, template_id=unit.template_id,
                                           freq=unit.freq, weight=unit.weight, tx_seq=tx_seq))
        self.batches.write(sid, existing + fresh)
        meta = SourceMeta(sid, source_uri or (old_meta.source_uri if old_meta else ""),
                          raw_sha256(raw_body) if raw_body else (old_meta.raw_sha256 if old_meta else ""),
                          kind, len(existing) + len(fresh), tx_seq)
        self.batches.write_meta(meta)
        if dead:
            write_json_atomic(self.layout.dlq(sid), dead)
        return LandReport(sid, len(fresh), skipped, len(dead))

    def annotate(self, draft: AnnotationDraft) -> InstanceRecord:
        """Stage 2：闸门通过翻 Verified，否则落 Rejected 并返回错误码。"""
        with self.lock.transaction() as tx_seq:
            frame = self._writable_frame(draft.frame_name)
            records = self.batches.read(draft.source_info_id)
            record, rest = self._bind(draft, frame, records, tx_seq)
            violations = check_annotation(record, frame, self.verified_keys(draft.source_info_id))
            if violations:
                record = record.replace(bind_status=BindStatus.REJECTED, reject_reason=violations[0].render())
            else:
                record = record.replace(bind_status=BindStatus.VERIFIED, reject_reason=None)
            self.batches.write(draft.source_info_id, rest + [record])
            self._refresh_cache(frame, draft.source_info_id, record)
        return record

    def _bind(self, draft, frame, records, tx_seq) -> tuple[InstanceRecord, list]:
        peers = [r for r in records if r.sent_key == (draft.line_no, draft.sent_idx)]
        if not peers:
            raise KeyError(f"单元不存在: {draft.source_info_id}@{draft.line_no}:{draft.sent_idx}")
        same = next((r for r in peers if r.target == draft.target), None)
        unbound = next((r for r in peers if r.target is None), None)
        base = same or unbound or peers[0]
        anno_id = same.anno_id if same else bound_anno_id(draft.source_info_id, draft.line_no, draft.sent_idx, draft.target.spans)
        if not same and any(r.anno_id == anno_id for r in records):
            raise DuplicateTargetError(f"目标跨度已存在: {anno_id}")
        record = base.replace(anno_id=anno_id, lu=draft.target.lu, frame_name=draft.frame_name,
                              bind_status=BindStatus.IN_PROGRESS, schema_version=frame.schema_version,
                              target=draft.target, labels=draft.labels, nulls=draft.nulls, tx_seq=tx_seq)
        drop = base.anno_id if base is unbound else None
        return record, [r for r in records if r.anno_id != drop and r.anno_id != anno_id]

    def _refresh_cache(self, frame: FrameDefinition, sid: str, record: InstanceRecord) -> None:
        if record.bind_status is BindStatus.VERIFIED and sid not in frame.source_info_ids:
            self.frames.write(frame.replace(source_info_ids=tuple(sorted(frame.source_info_ids + (sid,)))))
        index = load_anno_index(self.layout.publish(ANNO_INDEX))
        index[record.anno_id] = index_entry(sid, record)
        write_json_atomic(self.layout.publish(ANNO_INDEX), index)
        self._refresh_lex_unit(record.lu)

    def _refresh_lex_unit(self, lu: str) -> None:
        """只刷新受影响词元的链接层投影；全量重建留给 rebuild_projections。"""
        index = load_anno_index(self.layout.publish(ANNO_INDEX))
        sids = sorted({e["source_info_id"] for e in index.values() if e["lu"] == lu})
        samples = [(sid, r) for sid in sids for r in self.batches.read(sid) if r.lu == lu]
        unit = build_lex_unit(lu, self.frames.read_all(), verified_samples(samples), self.config.max_annotations_per_lu)
        write_json_atomic(self.layout.lex_unit(lu), unit.to_dict())

    def mark_golden(self, anno_ids: Iterable[str]) -> list[InstanceRecord]:
        """人工核验通过后登记为黄金集：原地修改 Schema 的前置条件。"""
        marked = []
        with self.lock.transaction():
            for anno_id in sorted(set(anno_ids)):
                sid, record = self._find(anno_id)
                if record.bind_status is not BindStatus.VERIFIED:
                    raise ValueError(f"仅 Verified 记录可登记黄金集: {anno_id}")
                self._writable_frame(record.frame_name)
                self.batches.write(sid, [record.replace(is_golden=True)])
                self._add_golden(record.frame_name, anno_id)
                marked.append(record)
        return marked

    def _add_golden(self, frame_name, anno_id) -> None:
        frame = self.frames.require(frame_name)
        if anno_id not in frame.golden_anno_ids:
            self.frames.write(frame.replace(golden_anno_ids=tuple(sorted(frame.golden_anno_ids + (anno_id,)))))

    def _find(self, anno_id) -> tuple[str, InstanceRecord]:
        entry = load_anno_index(self.layout.publish(ANNO_INDEX)).get(anno_id)
        sid = entry["source_info_id"] if entry else ""
        record = self.batches.find(sid, anno_id) if entry else None
        if record is None:
            raise KeyError(f"标注不存在: {anno_id}")
        return sid, record

    def _writable_frame(self, frame_name) -> FrameDefinition:
        frame = self.frames.read(frame_name)
        if frame is None:
            raise KeyError(f"框架不存在: {frame_name}")
        if frame.state in LOCKED_STATES:
            raise FrameLockedError(f"框架 {frame_name} 处于 {frame.state}，标注写入挂起")
        if frame.state is not FrameState.ACTIVE:
            raise GateViolationError([Violation("GATE-1", frame_name, "框架未 ACTIVE，拒绝接收标注请求")])
        return frame

    def rebuild_projections(self) -> ProjectionReport:
        with self.lock.exclusive():
            frames, report = rebuild_projections(
                self.frames.read_all(), list(self.batches.iter_all()), self.layout,
                self.frames, self.batches, self.config,
            )
        return report

    def verify_integrity(self):
        with self.lock.exclusive():
            return verify_integrity(self.layout, self.frames, self.batches, self.config, self._seed_loader)

    def stats(self) -> VaultStats:
        """写侧自迭代调度依据：未绑定单元、过载框架。"""
        units = verified = rejected = 0
        per_frame: dict[str, int] = {}
        for _, record in self.batches.iter_all():
            units += record.target is None
            verified += record.bind_status is BindStatus.VERIFIED
            rejected += record.bind_status is BindStatus.REJECTED
            if record.frame_name and record.bind_status is BindStatus.VERIFIED:
                per_frame[record.frame_name] = per_frame.get(record.frame_name, 0) + 1
        limit = self.config.writer.split_overload_threshold
        overloaded = sorted(n for n, count in per_frame.items() if count >= limit)
        return VaultStats(units, verified, rejected, per_frame, overloaded)
