"""运行/构建日志蒸馏算子：基于 Drain3 模板聚类与双漏斗门控。"""
from __future__ import annotations

import re
from typing import Any, Iterable, List

from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

from .filters import is_natural_language_dense, passes_syntactic_gatekeeper
from .models import DistilledUnit

_DEFAULT_MASKING = (
    (r"https?://[^\s\'\"]+", "URL"),
    (r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "IP"),
    (r"\b[0-9a-fA-F]{8,}\b", "HEX"),
    (r"(?:/[\w.-]+){2,}|\b[\w.-]+(?:/[\w.-]+){2,}", "PATH"),
    (r"\b\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b", "TIME"),
    (r"\b\d+(?:\.\d+)*\b", "NUM"),
)

_LEADING_BRACKETS_RE = re.compile(r"^(?:\[[^\]]+\]\s*)+[:\-]?\s*")
_LEADING_TIMESTAMP_RE = re.compile(
    r"^\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?\s*(?:\d+\s*)?(?:\[[^\]]+\]\s*)*[:\-]?\s*"
)
_LEADING_TRACE_RE = re.compile(r"^(?:\++|\.{3,})\s*")


def _build_drain3(sim_th: float = 0.45) -> TemplateMiner:
    config = TemplateMinerConfig()
    config.drain_sim_th = sim_th
    config.drain_depth = 4
    config.drain_max_children = 100
    config.mask_prefix = "<"
    config.mask_suffix = ">"
    config.masking_instructions = [
        MaskingInstruction(p, l) for p, l in _DEFAULT_MASKING
    ]
    return TemplateMiner(config=config)


def distill_log_lines(
    lines: Iterable[str],
    nlp: Any,
    *,
    sim_th: float = 0.45,
    min_freq: int = 1,
) -> List[DistilledUnit]:
    """流式蒸馏日志行迭代器 -> 按出现频次降序输出 DistilledUnit"""
    miner = _build_drain3(sim_th=sim_th)
    for raw in lines:
        line = _LEADING_BRACKETS_RE.sub("", raw)
        line = _LEADING_TIMESTAMP_RE.sub("", line)
        line = _LEADING_TRACE_RE.sub("", line).strip()
        if line:
            miner.add_log_message(line)

    clusters = sorted(miner.drain.clusters, key=lambda c: c.size, reverse=True)
    units: List[DistilledUnit] = []
    for cluster in clusters:
        if cluster.size < min_freq:
            continue
        tpl = cluster.get_template()
        if is_natural_language_dense(tpl) and passes_syntactic_gatekeeper(nlp, tpl):
            units.append(
                DistilledUnit(
                    text=tpl,
                    weight=cluster.size,
                    source_kind="log",
                )
            )
    return units
