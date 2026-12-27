"""写侧自迭代：未绑定单元 ➔ 建帧 ➔ 圈定目标词 ➔ 消歧标注 ➔ 闸门。离线周期，模型能力经协议注入。"""
from typing import NamedTuple, Optional, Protocol

from ..errors import DuplicateTargetError, FrameLockedError, GateViolationError
from ..schemas.enums import BindStatus
from ..schemas.frame import FrameDefinition
from ..schemas.instance import AnnotationDraft, InstanceRecord
from ..schemas.spans import TargetLabel
from ..activation.snapshot import VaultSnapshot
from .targeting import pending_records, sentence_order, suggest_targets


class SemanticModeler(Protocol):
    """语义建模能力契约。引擎自身零 LLM；由调用方注入（大模型、规则或测试桩）。"""

    def propose_frames(self, samples: list[InstanceRecord]) -> list[FrameDefinition]:
        """分支 B/C：读入未绑定证据，回答“该建哪些帧、挂哪些词元”。"""

    def propose_targets(self, record: InstanceRecord) -> list[TargetLabel]:
        """为目标词选取提供语义判断；返回空表示暂无可标注目标。"""

    def annotate(self, record: InstanceRecord, target: TargetLabel, candidates: list[str]) -> Optional[AnnotationDraft]:
        """语义消歧并给出槽位标注；返回 None 表示放弃该目标词。"""


class CycleReport(NamedTuple):
    scanned: int
    processed: int
    verified: int
    rejected: int
    frames_proposed: int
    frames_active: int
    violations: list
    needs_modeling: int
    overloaded: list


def run_cycle(writer, modeler: Optional[SemanticModeler], batch_size: int | None = None) -> CycleReport:
    """一个离线自迭代周期。无模型时只做确定性部分并如实上报待建模规模。"""
    limit = batch_size or writer.config.writer.max_annotation_batch
    stats = writer.stats()
    report = CycleReport(0, 0, 0, 0, 0, 0, [], stats.units, stats.overloaded)
    pending = pending_records(writer.batches, limit)
    report = _propose_frames(writer, modeler, report, pending)
    snapshot = VaultSnapshot.load(writer.layout.root, writer.config)
    return _annotate(writer, modeler, snapshot, sentence_order(pending), report)


def _propose_frames(writer, modeler, report: CycleReport, pending) -> CycleReport:
    if modeler is None or not pending:
        return report
    proposals = modeler.propose_frames([r for _, r in pending])
    outcomes = [writer.submit_frame(frame) for frame in proposals]
    return report._replace(
        frames_proposed=len(proposals),
        frames_active=sum(o.active for o in outcomes),
        violations=report.violations + [v for o in outcomes for v in o.violations],
        needs_modeling=report.needs_modeling,
    )


def _annotate(writer, modeler, snapshot: VaultSnapshot, ordered, report: CycleReport) -> CycleReport:
    processed = verified = rejected = 0
    for source_info_id, record in ordered:
        for target in _targets(modeler, snapshot, record):
            draft = modeler.annotate(record, target, _candidate_frames(snapshot, record)) if modeler else None
            if draft is None:
                continue
            result = _submit(writer, draft)
            if result is None:
                continue
            processed += 1
            verified += result is BindStatus.VERIFIED
            rejected += result is BindStatus.REJECTED
    return report._replace(scanned=len(ordered), processed=processed, verified=verified, rejected=rejected)


def _targets(modeler, snapshot, record) -> list[TargetLabel]:
    proposed = modeler.propose_targets(record) if modeler else []
    return proposed or [candidate.label(record.text_raw) for candidate in suggest_targets(snapshot, record)]


def _candidate_frames(snapshot: VaultSnapshot, record) -> list[str]:
    return [c.frame_name for c in suggest_targets(snapshot, record)]


def _submit(writer, draft: AnnotationDraft) -> BindStatus | None:
    """返回 None 表示被状态锁或重复提交跳过，不计入本周期统计。"""
    try:
        return writer.annotate(draft).bind_status
    except GateViolationError:  # 结构层拦截，不中断整个周期
        return BindStatus.REJECTED
    except (FrameLockedError, DuplicateTargetError):
        return None
