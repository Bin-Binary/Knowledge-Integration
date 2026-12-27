"""场景层写算子：新建/更新（U1）、废弃、删除（D1/D2 五步原子事务）。函数直接挂为写门面方法。"""
from typing import NamedTuple

from ..errors import FrameInUseError, FrameLockedError, GateViolationError
from ..gates import check_acyclic, check_frame_schema, check_frame_topology
from ..schemas.enums import DAG_RELATION_TYPES, BindStatus, DeletePolicy, FrameState, LOCKED_STATES, RelationType
from ..schemas.frame import FrameDefinition, FrameRelation

_UNBIND = dict(
    lu=None, frame_name=None, bind_status=BindStatus.CREATED, schema_version=None,
    target=None, labels=(), nulls=(), reject_reason=None, is_golden=False,
)


class FrameOutcome(NamedTuple):
    frame: FrameDefinition
    violations: list

    @property
    def active(self) -> bool:
        return self.frame.state is FrameState.ACTIVE


def submit_frame(writer, frame) -> FrameOutcome:
    """Stage 1：GATE-1 与拓扑门全过才发布 ACTIVE，否则锁定 DRAFT，下游拒绝使用。"""
    with writer.lock.transaction() as tx_seq:
        incoming = frame if isinstance(frame, FrameDefinition) else FrameDefinition.from_dict(frame)
        existing = writer.frames.read(incoming.frame_name)
        if existing and existing.state in LOCKED_STATES:
            raise FrameLockedError(f"框架 {existing.frame_name} 处于 {existing.state}")
        candidate = _candidate(existing, incoming, tx_seq)
        violations = _validate(writer, candidate)
        if not violations:
            candidate = candidate.replace(state=FrameState.ACTIVE)
        writer.frames.write(candidate)
        revived = _revive_drafts(writer, candidate.frame_name) if not violations else []
        writer.rebuild_projections()
    return FrameOutcome(candidate, violations + revived)


def _revive_drafts(writer, published) -> list:
    """新框架落成后，此前因指向它而断链滞留 DRAFT 的框架自动补链复活。"""
    revived = []
    for frame in writer.frames.read_all().values():
        if frame.state is FrameState.DRAFT and published in {r.target_frame for r in frame.relations}:
            if not _validate(writer, frame):
                writer.frames.write(frame.replace(state=FrameState.ACTIVE))
                revived.append(frame.frame_name)
    return revived


def _candidate(existing, incoming, tx_seq) -> FrameDefinition:
    if existing and existing.state is FrameState.ACTIVE:
        return _enrich(existing, incoming, tx_seq)
    keep = {"source_info_ids": existing.source_info_ids, "golden_anno_ids": existing.golden_anno_ids} if existing else {}
    return incoming.replace(state=FrameState.DRAFT, updated_tx=tx_seq, **keep)


def _enrich(existing, incoming, tx_seq) -> FrameDefinition:
    """U1 原地增量丰富：definition / FE / CoreSet 锁定不可变，仅并集追加 LU 与关系。"""
    if incoming.schema_version != existing.schema_version or incoming.frame_elements != existing.frame_elements:
        raise ValueError("结构变更必须走 mutate_frame 事务，不得经 submit_frame")
    seen = {(r.relation_type, r.target_frame) for r in existing.relations}
    additions = tuple(r for r in incoming.relations if (r.relation_type, r.target_frame) not in seen)
    return existing.replace(
        lex_units=existing.lex_units + tuple(lu for lu in incoming.lex_units if lu not in existing.lex_units),
        relations=existing.relations + additions,
        updated_tx=tx_seq,
    )


def _validate(writer, candidate) -> list:
    others = {n: f for n, f in writer.frames.read_all().items() if n != candidate.frame_name}
    graph = {**others, candidate.frame_name: candidate}
    return check_frame_schema(candidate) + check_frame_topology(candidate, others) + check_acyclic(graph)


def deprecate_frame(writer, frame_name: str) -> FrameDefinition:
    """ACTIVE -> DEPRECATED；实例证据保留，读侧不再激活。再次 submit 可重新发布。"""
    with writer.lock.transaction() as tx_seq:
        frame = writer.frames.require(frame_name)
        if frame.state in LOCKED_STATES:
            raise FrameLockedError(f"框架 {frame_name} 处于 {frame.state}")
        frame = frame.replace(state=FrameState.DEPRECATED, updated_tx=tx_seq)
        writer.frames.write(frame)
        writer.rebuild_projections()
    return frame


def delete_frame(writer, frame_name: str, policy: DeletePolicy = DeletePolicy.RESTRICT) -> list[str]:
    """先断引用 ➔ 后删实体 ➔ 实例解绑回 Created ➔ 重建投影。返回被改写的上游框架名。"""
    with writer.lock.transaction() as tx_seq:
        frames = writer.frames.read_all()
        target = frames.pop(frame_name, None)
        if target is None:
            raise KeyError(f"框架不存在: {frame_name}")
        if target.state in LOCKED_STATES:
            raise FrameLockedError(f"框架 {frame_name} 处于 {target.state}")
        touched = _detach(frames, target, policy)
        writer.frames.move_to_trash(frame_name, tx_seq)
        for name in touched:
            writer.frames.write(frames[name])
        _unbind_instances(writer, target)
        writer.rebuild_projections()
    return sorted(touched)


def _detach(frames, target, policy) -> set:
    incoming = [(f, rel) for f in frames.values() for rel in f.relations if rel.target_frame == target.frame_name]
    if incoming and policy is DeletePolicy.RESTRICT:
        raise FrameInUseError(target.frame_name, sorted({f.frame_name for f, _ in incoming}))
    exit_edge = next((r for r in target.relations if r.relation_type in DAG_RELATION_TYPES), None)
    touched = set()
    for frame, rel in incoming:
        kept = tuple(r for r in frame.relations if r != rel)
        if policy is DeletePolicy.REPARENT and rel.relation_type in DAG_RELATION_TYPES and exit_edge:
            kept += (FrameRelation(rel.relation_type, exit_edge.target_frame, rel.note),)
        frames[frame.frame_name] = frame.replace(relations=kept)
        touched.add(frame.frame_name)
    for name in touched:
        frames[name] = _drop_orphan_precedes(frames[name], frames)
    for name in touched:  # 重挂载后重跑拓扑门，失败即整体中止，不留半截删除
        found = check_frame_topology(frames[name], frames)
        if found:
            raise GateViolationError(found)
    return touched


def _drop_orphan_precedes(frame, frames) -> FrameDefinition:
    """共父节点被删后，失去时序约束的 Precedes 边随之剥离。"""
    kept = []
    for rel in frame.relations:
        other = frames.get(rel.target_frame)
        shared = other and {r.target_frame for r in frame.relations} & {
            r.target_frame for r in other.relations if r.relation_type is RelationType.SUBFRAME_OF
        } and any(r.relation_type is RelationType.SUBFRAME_OF for r in frame.relations)
        if rel.relation_type is RelationType.PRECEDES and not shared:
            continue
        kept.append(rel)
    return frame.replace(relations=tuple(kept))


def _unbind_instances(writer, target) -> None:
    """D3：该框架的标注退回 Created 单元；同句其它目标词的记录保留。"""
    for sid in writer.layout.batch_ids():
        records = writer.batches.read(sid)
        if not any(r.frame_name == target.frame_name for r in records):
            continue
        rest = [r for r in records if r.frame_name != target.frame_name]
        kept_keys = {r.sent_key for r in rest}
        rest += [r.replace(**_UNBIND) for r in records if r.frame_name == target.frame_name and r.sent_key not in kept_keys]
        writer.batches.write(sid, rest)
