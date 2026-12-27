"""候选目标词发现：读写同源。复用读侧快照与确定性计分，为未绑定单元圈定 (目标词, 候选框架)。"""
import re
from dataclasses import dataclass
from typing import Iterable

from ..config import EngineConfig, with_config
from ..schemas.instance import InstanceRecord
from ..schemas.spans import Span, TargetLabel, make_label
from ..activation.normalizer import is_cjk
from ..activation.scoring import score_frames
from ..activation.snapshot import VaultSnapshot

_INFLECTION = r"(?:e[ds]?|ing|s|ies)?"
_ASCII_WORD = re.compile(r"[A-Za-z0-9]+")


@dataclass(frozen=True)
class TargetCandidate:
    lu: str
    surface: str
    spans: tuple[Span, ...]
    frame_name: str
    score: float

    def label(self, text_raw: str) -> TargetLabel:
        return make_label(TargetLabel, text_raw, self.spans, self.lu)


def suggest_targets(snapshot: VaultSnapshot, record: InstanceRecord, config: EngineConfig | None = None):
    """返回按得分降序的候选目标词；只看 ACTIVE 框架，供消歧阶段（分支 A/B）使用。"""
    config = with_config(config)
    tokens = _ascii_words(record.text_raw)
    visible = snapshot.visible()
    scored = [c for c in score_frames(record.text_raw, tokens, snapshot, config.score) if c.frame_name in visible]
    return [c for c in _locate(record.text_raw, snapshot, scored) if c.score >= config.score.min_score]


def _ascii_words(text: str) -> tuple[str, ...]:
    return tuple(w.lower() for w in _ASCII_WORD.findall(text))


def _locate(text: str, snapshot: VaultSnapshot, scored) -> list[TargetCandidate]:
    """每个命中框架取一个表面词形与跨度：中文按子串，英文按词边界（容忍屈折）。"""
    found = []
    for candidate in scored:
        frame = snapshot.frames[candidate.frame_name]
        for lu in sorted(frame.lex_units):
            span = _span_of(text, lu)
            if span:
                found.append(TargetCandidate(lu, text[span[0]:span[1]], (span,), frame.frame_name, candidate.score))
                break
    return found


def _span_of(text: str, lu: str):
    if is_cjk(lu):
        start = text.find(lu)
        return (start, start + len(lu)) if start >= 0 else None
    stem = lu.rpartition(".")[0]
    match = re.search(rf"\b{re.escape(stem)}{_INFLECTION}\b", text, re.IGNORECASE)
    return match.span() if match else None


def pending_records(batches, limit: int) -> list[tuple[str, InstanceRecord]]:
    """未绑定单元按权重降序取样（跨句指代要求处理时再按句序升序，见 cycle）。"""
    pending = [(sid, r) for sid, r in batches.iter_all() if r.target is None]
    pending.sort(key=lambda item: (-item[1].weight, item[1].line_no, item[1].sent_idx, item[0]))
    return pending[:limit]


def sentence_order(items: Iterable[tuple[str, InstanceRecord]]) -> list[tuple[str, InstanceRecord]]:
    """同批内严格按 (line_no, sent_idx) 升序：DNI 引用的前置句须先处理。"""
    return sorted(items, key=lambda item: (item[0], item[1].line_no, item[1].sent_idx))
