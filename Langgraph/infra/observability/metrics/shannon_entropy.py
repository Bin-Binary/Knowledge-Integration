import math
from collections import Counter
from typing import Any, Dict

from infra.observability.core import MetricCalculatorProtocol, MetricRegistry


@MetricRegistry.register("shannon_entropy")
class ShannonEntropyMetric(MetricCalculatorProtocol):
    """内置自发现指标算子：计算零阶字符级香农熵（bits/char）与总信息量（bits）"""

    @property
    def name(self) -> str:
        return "shannon_entropy"

    def compute(self, text: str, raw_item: Any = None) -> Dict[str, float]:
        n = len(text)
        if n == 0:
            return {
                "shannon_entropy": 0.0,
                "total_bits": 0.0,
                "char_count": 0.0,
                "unique_chars": 0.0,
            }
        counts = Counter(text)
        entropy = -sum((c / n) * math.log2(c / n) for c in counts.values())
        return {
            "shannon_entropy": round(entropy, 4),
            "total_bits": round(entropy * n, 2),
            "char_count": float(n),
            "unique_chars": float(len(counts)),
        }
