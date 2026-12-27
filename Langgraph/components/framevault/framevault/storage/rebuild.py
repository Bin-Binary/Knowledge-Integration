"""投影重建入口（写入侧唯一合法路径）：instances/ ➔ frames 缓存 / lex_units / publish。"""
from typing import NamedTuple

from ..projections import (
    build_anno_index, build_frame_index, build_lex_unit, lex_unit_names, verified_samples,
)
from ..schemas.frame import FrameDefinition
from ..schemas.instance import InstanceRecord
from ..schemas.lex_unit import LexUnitDefinition
from .batch_store import BatchStore
from .frame_store import FrameStore
from .json_io import read_json, write_json_atomic
from .layout import ANNO_INDEX, FRAME_INDEX, VaultLayout


class ProjectionReport(NamedTuple):
    violations: list
    orphan_frames: list
    lex_unit_count: int
    index_size: int

    @property
    def is_clean(self) -> bool:
        return not self.violations and not self.orphan_frames


def derived_handles(frames, samples) -> tuple[dict, dict]:
    """框架 ➔ 派生 source_info_ids；(lu, frame) ➔ Verified 代表样本。"""
    grouped = verified_samples(samples)
    handles = {
        name: sorted({sid for (_, frame_name), items in grouped.items() if frame_name == name for sid, _ in items})
        for name in frames
    }
    return handles, grouped


def _refresh_frames(frames, handles, batch_store, frame_store) -> list[str]:
    orphans = []
    for name, frame in frames.items():
        derived = tuple(handles[name])
        # 孤儿：词汇框架派生归零，且缓存句柄全部不可解析（从未有过证据的新框架不算）
        stale_orphan = frame.is_lexical and not frame.is_seed and not derived and bool(frame.source_info_ids) and not any(
            batch_store.exists(sid) for sid in frame.source_info_ids
        )
        if stale_orphan:
            orphans.append(name)
        if derived != frame.source_info_ids:
            frames[name] = frame.replace(source_info_ids=derived)
            frame_store.write(frames[name])
    return orphans


def _write_lex_units(frames, grouped, layout, config) -> int:
    names = sorted(set(lex_unit_names(frames)))
    for lu in names:
        unit = build_lex_unit(lu, frames, grouped, config.max_annotations_per_lu)
        write_json_atomic(layout.lex_unit(lu), unit.to_dict())
    stale = {p.stem for p in (layout.root / "lex_units").glob("*.json")} - set(names)
    for lu in stale:
        layout.lex_unit(lu).unlink(missing_ok=True)
    return len(names)


def rebuild_projections(
    frames: dict[str, FrameDefinition],
    samples: list[tuple[str, InstanceRecord]],
    layout: VaultLayout,
    frame_store: FrameStore,
    batch_store: BatchStore,
    config,
) -> tuple[dict, ProjectionReport]:
    """幂等：同一实例层输入恒得同一投影输出。调用方须持写锁。"""
    handles, grouped = derived_handles(frames, samples)
    orphans = _refresh_frames(frames, handles, batch_store, frame_store)
    lex_unit_count = _write_lex_units(frames, grouped, layout, config)
    anno_index = build_anno_index(samples)
    write_json_atomic(layout.publish(ANNO_INDEX), anno_index)
    write_json_atomic(layout.publish(FRAME_INDEX), build_frame_index(frames))
    return frames, ProjectionReport(
        _cross_check(frames, anno_index, layout), sorted(orphans), lex_unit_count, len(anno_index)
    )


def _cross_check(frames, anno_index, layout) -> list:
    """C1 断指针 / C2 越界绑定：链接层投影与实例层、场景层的一致性。"""
    from ..gates import Violation

    found = []
    for path in sorted((layout.root / "lex_units").glob("*.json")):
        unit = LexUnitDefinition.from_dict(read_json(path))
        for bound in unit.bound_frames:
            frame = frames.get(bound.frame_name)
            if frame is None or unit.name not in frame.lex_units:
                found.append(Violation("C2", unit.name, f"绑定框架越界 {bound.frame_name}"))
        for anno in unit.annotations:
            if anno.anno_id not in anno_index:
                found.append(Violation("C1", unit.name, f"价模式指向不存在标注 {anno.anno_id}"))
    return found
