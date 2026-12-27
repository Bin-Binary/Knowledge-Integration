"""启动期与周期自愈健康检查：verify_integrity() -> HealthReport。"""
from typing import NamedTuple, Optional

from .gates import Violation
from .projections import index_entry, load_anno_index, load_frame_index
from .schemas.enums import FrameState
from .schemas.frame import FrameDefinition
from .schemas.lex_unit import LexUnitDefinition
from .schemas.spans import slice_text
from .storage.batch_store import BatchStore
from .storage.frame_store import FrameStore
from .storage.json_io import read_json
from .storage.layout import ANNO_INDEX, FRAME_INDEX, VaultLayout
from .storage.rebuild import rebuild_projections


class HealthReport(NamedTuple):
    violations: list
    orphan_frames: list
    checked: int
    healed: bool

    @property
    def is_clean(self) -> bool:
        return not self.violations and not self.orphan_frames


def verify_integrity(
    layout: VaultLayout, frame_store: FrameStore, batch_store: BatchStore, config,
    seed_loader: Optional[callable] = None,
) -> HealthReport:
    """全量确定性扫描。原生断链可借 seed_loader 懒加载自愈；投影漂移自动重建。"""
    frames = frame_store.read_all()
    healed = _heal_seeds(frames, frame_store, seed_loader)
    samples = list(batch_store.iter_all())
    found = _check_frames(frames, batch_store) + _check_records(frames, samples)
    drift = _check_projections(frames, samples, layout)
    if drift or healed:
        frames, report = rebuild_projections(frames, samples, layout, frame_store, batch_store, config)
        return HealthReport(found + report.violations, report.orphan_frames, len(samples), True)
    return HealthReport(found, [], len(samples), False)


def _heal_seeds(frames, frame_store, seed_loader) -> bool:
    if seed_loader is None:
        return False
    missing = {rel.target_frame for f in frames.values() for rel in f.relations} - set(frames)
    healed = False
    for name in sorted(missing):
        data = seed_loader(name)
        if not data:
            continue
        seed = FrameDefinition.from_dict({**data, "is_seed": True, "source_info_ids": []})
        frames[name] = seed.replace(state=FrameState.ACTIVE)
        frame_store.write(frames[name])
        healed = True
    return healed


def _check_frames(frames, batch_store) -> list:
    found = []
    for frame in frames.values():
        for rel in frame.relations:
            if rel.target_frame not in frames:
                found.append(Violation("GATE-4.0", frame.frame_name, f"断链 -> {rel.target_frame}"))
        for sid in frame.source_info_ids:
            if not batch_store.exists(sid):
                found.append(Violation("HANDLE", frame.frame_name, f"缓存句柄不可解析 {sid}"))
    return found


def _check_records(frames, samples) -> list:
    """C4 跨层串扰 / C5 偏移漂移。"""
    found = []
    for sid, record in samples:
        if record.lu:
            frame = frames.get(record.frame_name)
            if frame is None or record.lu not in frame.lex_units:
                found.append(Violation("C4", record.anno_id, "实例挂到未绑定框架"))
        found += [
            Violation("C5", record.anno_id, "偏移与文本不符")
            for label in ([record.target] if record.target else []) + list(record.labels)
            if label.text != slice_text(record.text_raw, label.spans)
        ]
    return found


def _check_projections(frames, samples, layout) -> int:
    """C3 投影失联 + 注册表一致性；返回漂移条数（>0 即需重建）。"""
    index = load_anno_index(layout.publish(ANNO_INDEX))
    drift = sum(1 for sid, r in samples if r.lu and index.get(r.anno_id) != index_entry(sid, r))
    drift += sum(1 for _, r in samples if not r.lu and r.anno_id in index)
    catalog = {item["frame_name"] for item in load_frame_index(layout.publish(FRAME_INDEX))}
    return drift + (0 if catalog == set(frames) else 1)


def read_lex_unit(layout: VaultLayout, lu: str) -> LexUnitDefinition | None:
    data = read_json(layout.lex_unit(lu))
    return LexUnitDefinition.from_dict(data) if data else None
