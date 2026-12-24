"""运行/构建日志蒸馏算子：基于 Drain3 模板聚类与双漏斗门控。"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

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


def _line_span(raw_text: str, line_no: int) -> Optional[Tuple[int, int]]:
    """把行号换算为原文逐字字符区间（行级锚点，供信息层水合定位）"""
    if not raw_text or line_no <= 0:
        return None
    offset = 0
    for index, raw_line in enumerate(raw_text.split("\n"), start=1):
        end = offset + len(raw_line.rstrip("\r"))
        if index == line_no:
            return (offset, end)
        offset = end + 1
    return None


def distill_log_lines(
    lines: Iterable[str],
    nlp: Any,
    *,
    sim_th: float = 0.45,
    min_freq: int = 1,
    info_id: str = "",
    raw_text: str = "",
) -> List[DistilledUnit]:
    """流式蒸馏日志行迭代器 -> 按出现频次降序输出 DistilledUnit

    weight 恒为 1.0（模板本身无位置权重），freq 为模板聚合频次；
    line_no 记录该模板首次出现的源文件行号，span 为该行的逐字字符区间，
    供信息层逐字水合还原（text 为模板化投影，逐字事实以 span 指向的原始行为准）。
    """
    miner = _build_drain3(sim_th=sim_th)
    first_line_no: Dict[int, int] = {}
    for idx, raw in enumerate(lines, start=1):
        line = _LEADING_BRACKETS_RE.sub("", raw)
        line = _LEADING_TIMESTAMP_RE.sub("", line)
        line = _LEADING_TRACE_RE.sub("", line).strip()
        if line:
            result = miner.add_log_message(line)
            cluster_id = result.get("cluster_id") if isinstance(result, dict) else None
            if cluster_id is not None:
                first_line_no.setdefault(cluster_id, idx)

    clusters = sorted(miner.drain.clusters, key=lambda c: c.size, reverse=True)
    units: List[DistilledUnit] = []
    for cluster in clusters:
        if cluster.size < min_freq:
            continue
        tpl = cluster.get_template()
        if is_natural_language_dense(tpl) and passes_syntactic_gatekeeper(nlp, tpl):
            line_no = first_line_no.get(cluster.cluster_id, 0)
            units.append(
                DistilledUnit(
                    text=tpl,
                    weight=1.0,
                    source_kind="log",
                    freq=cluster.size,
                    info_id=info_id,
                    line_no=line_no,
                    span=_line_span(raw_text, line_no),
                )
            )
    return units