"""跨源候选词元（Candidate LU）并行挖掘调度器（支持纯英文、纯中文及中英混合语义）。"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence

import spacy

from .cjk_extractor import extract_cjk_lus
from .en_extractor import extract_en_lus
from .models import CandidateLU, DistilledUnit


class CandidateLUMiner:
    """并行双通道候选词元挖掘器"""

    def __init__(self, nlp: Optional[Any] = None, spacy_model: str = "en_core_web_sm") -> None:
        self._nlp = nlp or spacy.load(spacy_model, disable=["ner"])

    def mine(
        self,
        units: Sequence[DistilledUnit],
        *,
        min_weighted_freq: int = 5,
        max_examples_per_lu: int = 5,
    ) -> List[CandidateLU]:
        stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {"freq": 0, "category": "", "sources": set(), "examples": []}
        )

        sorted_units = sorted(units, key=lambda u: u.weight, reverse=True)

        for unit in sorted_units:
            # 并行双通道提取：同时运行中文提取与抗干扰英文提取，合并去重
            cjk_pairs = extract_cjk_lus(unit.text)
            en_pairs = extract_en_lus(self._nlp, unit.text)
            merged_pairs = list(dict.fromkeys([*cjk_pairs, *en_pairs]))

            for lu_name, category in merged_pairs:
                entry = stats[lu_name]
                entry["freq"] += int(unit.freq * unit.weight)
                if not entry["category"]:
                    entry["category"] = category
                entry["sources"].add(unit.source_kind)
                if len(entry["examples"]) < max_examples_per_lu and unit.text not in entry["examples"]:
                    entry["examples"].append(unit.text)

        results = [
            CandidateLU(
                lu=lu_name,
                category=data["category"],
                weighted_freq=data["freq"],
                sources=sorted(data["sources"]),
                examples=data["examples"],
            )
            for lu_name, data in stats.items()
            if data["freq"] >= min_weighted_freq
        ]
        return sorted(results, key=lambda item: item.weighted_freq, reverse=True)