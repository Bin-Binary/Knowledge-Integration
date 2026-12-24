# /components/internal_knowledge/storage/instance_binder.py
"""实例层确定性回填：按链接层路由表把草稿实例绑定为 (lu, frame_name, target, labels)。

只做词面匹配与 FE 正则抽取，不做语义猜测：多框架候选无法唯一收敛时保持 Created 并上报，
因此同一批语料重跑恒得同一结果（幂等，且无需 LLM 参与阶段三）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from components.internal_knowledge.schemas.instance import (
    BindStatus,
    InstanceRecord,
    SpanLabel,
)
from components.internal_knowledge.schemas.lex_unit import LexUnitDefinition
from components.internal_knowledge.storage import instance_vault, lex_unit_vault, vault_io

BINDABLE_STATUSES = frozenset({BindStatus.CREATED, BindStatus.IN_PROGRESS})
FE_GROUP_NAME = "FE"
OUTCOME_BOUND = "bound"
OUTCOME_AMBIGUOUS = "ambiguous"
OUTCOME_UNBOUND = "unbound"


@dataclass
class BackfillReport:
    """回填结果：`ambiguous` 需 AI 补建路由，`unbound` 说明该行无任何词元命中"""

    updated_sources: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)
    total_records: int = 0
    bound_records: int = 0
    ambiguous_records: int = 0
    unbound_records: int = 0


def lu_stem(lu_name: str) -> str:
    """词元主键去词性后缀得到词面（refactor.v ➔ refactor）"""
    return lu_name.rsplit(".", 1)[0]


def _find_target(text: str, stem: str) -> Optional[Tuple[int, int]]:
    """词面在逐字行中的首次出现区间（大小写不敏感，词边界对齐）"""
    if not stem:
        return None
    match = re.search(r"\b" + re.escape(stem) + r"\b", text, re.IGNORECASE)
    if match is None or match.end() <= match.start():
        return None
    return match.start(), match.end()


def _fe_labels(
    text: str,
    unit: LexUnitDefinition,
    frame_name: str,
    allowed_fes: Sequence[str],
    taken: List[Tuple[int, int]],
) -> List[SpanLabel]:
    """按配价规则正则抽取 FE 槽位跨度（仅取白名单槽位，跳过与触发词重叠区间）"""
    labels: List[SpanLabel] = []
    allowed = set(allowed_fes)
    spans: List[Tuple[int, int]] = list(taken)
    for valence in unit.valences:
        if valence.frame_name != frame_name:
            continue
        for fe_name, realizations in valence.fe_realizations.items():
            if fe_name not in allowed:
                continue
            for realization in realizations:
                try:
                    match = re.search(realization.pattern, text)
                except re.error:
                    continue
                if match is None:
                    continue
                if FE_GROUP_NAME in match.re.groupindex:
                    start, end = match.span(FE_GROUP_NAME)
                else:
                    start, end = match.span()
                if end <= start:
                    continue
                if any(start < tail and head < end for head, tail in spans):
                    continue
                try:
                    label = SpanLabel(
                        span_text=text[start:end], start=start, end=end, fe=fe_name
                    )
                except ValueError:
                    continue
                labels.append(label)
                spans.append((start, end))
                break
    return labels


def _bind(record: InstanceRecord, units: Dict[str, LexUnitDefinition]):
    """单条实例绑定：词面命中 ➔ 框架候选集收敛 ➔ 触发词跨度 + FE 槽位"""
    matches: List[Tuple[str, LexUnitDefinition, Tuple[int, int]]] = []
    for lu_name, unit in units.items():
        span = _find_target(record.text_raw, lu_stem(lu_name))
        if span is not None:
            matches.append((lu_name, unit, span))
    if not matches:
        return record, OUTCOME_UNBOUND

    routes: Dict[str, List[Tuple[str, object, Tuple[int, int]]]] = {}
    for lu_name, unit, span in matches:
        for bound in unit.bound_frames:
            routes.setdefault(bound.frame_name, []).append((lu_name, bound, span))
    if len(routes) != 1:
        return record, OUTCOME_AMBIGUOUS

    frame_name, picks = next(iter(routes.items()))
    lu_name, bound, span = min(picks, key=lambda item: (item[2][0], item[0]))
    target = SpanLabel(
        span_text=record.text_raw[span[0] : span[1]],
        start=span[0],
        end=span[1],
        lu=lu_name,
    )
    labels = _fe_labels(
        record.text_raw, units[lu_name], frame_name, bound.allowed_fes, [span]
    )
    payload = {
        **record.model_dump(),
        "lu": lu_name,
        "frame_name": frame_name,
        "target": target.model_dump(),
        "labels": [label.model_dump() for label in labels],
        "bind_status": BindStatus.FINISHED_INITIAL,
    }
    return InstanceRecord.model_validate(payload), OUTCOME_BOUND


def backfill_bindings(
    layout: vault_io.VaultLayout,
    units: Optional[Dict[str, LexUnitDefinition]] = None,
) -> BackfillReport:
    """全量回填：仅处理 Created / In_Progress 实例，已绑定者原样保留（幂等）"""
    report = BackfillReport()
    if units is None:
        units, violations = lex_unit_vault.scan_lex_units(layout.lex_units_dir)
        report.violations.extend(violations)
    if not units:
        return report

    for source_info_id in instance_vault.iter_instance_ids(layout.instances_dir):
        records = instance_vault.read_instances(layout, source_info_id)
        if not records:
            continue
        report.total_records += len(records)
        changed = False
        rebuilt: List[InstanceRecord] = []
        for record in records:
            if record.bind_status not in BINDABLE_STATUSES:
                rebuilt.append(record)
                continue
            bound, outcome = _bind(record, units)
            if outcome == OUTCOME_BOUND:
                report.bound_records += 1
                changed = True
            elif outcome == OUTCOME_AMBIGUOUS:
                report.ambiguous_records += 1
            else:
                report.unbound_records += 1
            rebuilt.append(bound)
        if changed:
            instance_vault.write_instances(layout, source_info_id, rebuilt)
            report.updated_sources.append(source_info_id)

    if report.updated_sources:
        instance_vault.refresh_anno_index(layout)
    return report