"""语料蒸馏层（Stage 1）：异构语料清洗 -> 统一 DistilledUnit -> 候选词元种子。

对外仅暴露以下入口：
  * MultiSourceCorpusDistiller：按后缀 / 内容嗅探统一分发（日志/文档/代码/配置）
  * CandidateLUMiner：跨源候选词元挖掘（Stage 2）
  * ingest_direct_text / ingest_file：文件与直接文本双通道摄入（含实例层落盘）
  * DistilledUnit / CandidateLU：跨源统一数据契约
"""
from __future__ import annotations

from .ingest import (
    detect_suffix,
    ingest_direct_text,
    ingest_file,
    make_info_id,
    materialize_information,
    split_frontmatter,
)
from .lu_miner import CandidateLUMiner
from .models import CandidateLU, DistilledUnit, SourceKind
from .router import MultiSourceCorpusDistiller

__all__ = [
    "CandidateLU",
    "CandidateLUMiner",
    "DistilledUnit",
    "MultiSourceCorpusDistiller",
    "SourceKind",
    "detect_suffix",
    "ingest_direct_text",
    "ingest_file",
    "make_info_id",
    "materialize_information",
    "split_frontmatter",
]