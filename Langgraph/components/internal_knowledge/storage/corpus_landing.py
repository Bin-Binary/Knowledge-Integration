# /components/internal_knowledge/storage/corpus_landing.py
"""确定性投料管道：清洗后语料 ➔ 蒸馏单元 ➔ 实例层草稿（全程无 LLM 参与）。

代理只需指定语料文件路径（或已就绪正文）与 `source_info_id`，
去噪 / 蒸馏 / 逐字落盘 / 候选词元清单全部由本模块确定性完成：
「投什么」由 AI 决策，「怎么落」不由 AI 决策，这是 I2 铁律的结构性保障。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from components.internal_knowledge.storage import instance_ingest, vault_io

MAX_SAMPLES = 12
MAX_LU_CANDIDATES = 20
MAX_EXAMPLE_CHARS = 160


@dataclass
class CorpusLandingReport:
    """投料结果：既回报落盘事实，也回报 AI 建模所需的调度清单"""

    source_info_id: str
    corpus_path: str = ""
    total_units: int = 0
    landed_records: int = 0
    lu_candidates: List[Dict[str, Any]] = field(default_factory=list)
    samples: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_info_id": self.source_info_id,
            "corpus_path": self.corpus_path,
            "total_units": self.total_units,
            "landed_records": self.landed_records,
            "lu_candidates": self.lu_candidates,
            "samples": self.samples,
        }


_DEFAULT_TOOLKIT: Optional[Tuple[Any, Any]] = None


def _load_toolkit(
    distiller: Any = None, miner: Any = None
) -> Tuple[Any, Any]:
    """装配蒸馏算子（外部注入优先；缺省复用进程内单例，避免每次投料重复加载 spaCy）"""
    if distiller is not None:
        return distiller, miner or _miner_of(distiller)
    global _DEFAULT_TOOLKIT
    if _DEFAULT_TOOLKIT is None:
        from components.corpus_distiller import MultiSourceCorpusDistiller

        distiller = MultiSourceCorpusDistiller()
        _DEFAULT_TOOLKIT = (distiller, _miner_of(distiller))
    return _DEFAULT_TOOLKIT


def _miner_of(distiller: Any) -> Any:
    from components.corpus_distiller import CandidateLUMiner

    return CandidateLUMiner(nlp=distiller.nlp)


def clean_corpus_body(corpus_path: Path) -> str:
    """剥离 Frontmatter 得到清洗后正文。

    刻意不做 strip：蒸馏算子按正文换行切分计 1-based 行号，
    落盘时同一份正文必须逐字对齐，任何裁剪都会造成行号漂移。
    """
    from components.corpus_distiller import split_frontmatter

    raw = Path(corpus_path).read_text(encoding="utf-8")
    _, body = split_frontmatter(raw)
    return body


def _picked_units(units: List[Any]) -> Dict[int, Any]:
    """按行号取最强证据单元（单元已按频次降序输出，首个即最强）"""
    picked: Dict[int, Any] = {}
    for unit in units:
        line_no = int(getattr(unit, "line_no", 0) or 0)
        if line_no > 0 and line_no not in picked:
            picked[line_no] = unit
    return picked


def build_samples(body: str, units: List[Any]) -> List[Dict[str, Any]]:
    """逐字样本清单（供 AI 建模取证，按权重降序取前 N 条）"""
    picked = _picked_units(units)
    rows: List[Dict[str, Any]] = []
    for line_no, text in instance_ingest.hydrate_verbatim_lines(body, units):
        unit = picked.get(line_no)
        if unit is None:
            continue
        rows.append(
            {
                "line_no": line_no,
                "text": text,
                "weight": float(getattr(unit, "weight", 1.0) or 1.0),
                "freq": int(getattr(unit, "freq", 0) or 0),
            }
        )
    rows.sort(key=lambda row: (-row["weight"], row["line_no"]))
    return rows[:MAX_SAMPLES]


def build_lu_candidates(miner: Any, units: List[Any]) -> List[Dict[str, Any]]:
    """候选词元清单（中间产物不落盘；供 AI 决定建哪些词元与框架）"""
    mined = miner.mine(units, min_weighted_freq=1, max_examples_per_lu=2)
    return [
        {
            "lu": item.lu,
            "category": item.category,
            "weighted_freq": item.weighted_freq,
            "sources": list(item.sources),
            "examples": [example[:MAX_EXAMPLE_CHARS] for example in item.examples],
        }
        for item in mined[:MAX_LU_CANDIDATES]
    ]


def land_body(
    layout: vault_io.VaultLayout,
    body: str,
    *,
    source_info_id: str,
    suffix: str = ".md",
    corpus_path: str = "",
    min_log_freq: int = 1,
    merge: bool = True,
    distiller: Any = None,
    miner: Any = None,
) -> CorpusLandingReport:
    """已就绪清洗后正文 ➔ 实例层草稿（幂等增量），返回落盘事实与建模调度清单"""
    sid = (source_info_id or "").strip()
    if not sid:
        raise ValueError("source_info_id 不能为空")
    if not (body or "").strip():
        raise ValueError("语料正文为空，无法投料")

    distiller, miner = _load_toolkit(distiller, miner)
    units = distiller.distill_text(
        body, suffix=suffix.lower(), min_log_freq=min_log_freq, info_id=sid
    )
    _, added = instance_ingest.land_distilled_instances(
        layout, sid, body, units, merge=merge
    )
    report = CorpusLandingReport(
        source_info_id=sid,
        corpus_path=corpus_path,
        total_units=len(units),
        landed_records=added,
    )
    report.samples = build_samples(body, units)
    report.lu_candidates = build_lu_candidates(miner, units)
    return report


def land_corpus(
    layout: vault_io.VaultLayout,
    corpus_path: str,
    *,
    source_info_id: str = "",
    min_log_freq: int = 1,
    merge: bool = True,
    distiller: Any = None,
    miner: Any = None,
) -> CorpusLandingReport:
    """清洗后语料文件 ➔ 实例层草稿（幂等增量），source_info_id 缺省取文件名去后缀"""
    path = Path(corpus_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"语料文件不存在: {corpus_path}")
    sid = (source_info_id or path.stem).strip()
    if not sid:
        raise ValueError("source_info_id 无法从文件名推导，请显式指定")
    return land_body(
        layout,
        clean_corpus_body(path),
        source_info_id=sid,
        suffix=path.suffix or ".md",
        corpus_path=str(path),
        min_log_freq=min_log_freq,
        merge=merge,
        distiller=distiller,
        miner=miner,
    )