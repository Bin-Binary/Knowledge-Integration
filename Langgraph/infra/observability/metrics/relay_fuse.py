"""接力熔断指标算子（R9）：把「设计内自愈」与「真实失败」在监控口径上分开计数。

输入文本约定：形如 `steps=<总步数>;relay_fuse=<熔断步数>;failures=<真实失败数>` 的轻量摘要，
由调用方按会话汇总后传入；解析失败一律降级为 0，绝不抛错污染主链路。
"""
from __future__ import annotations

from typing import Any, Dict

from infra.observability.core import MetricCalculatorProtocol, MetricRegistry

_SUMMARY_SEPARATOR = ";"
_FIELD_SEPARATOR = "="


def _parse_summary(text: str) -> Dict[str, int]:
    """解析 `k=v;k=v` 摘要：非法片段静默丢弃"""
    parsed: Dict[str, int] = {}
    for chunk in str(text or "").split(_SUMMARY_SEPARATOR):
        key, _, raw = chunk.partition(_FIELD_SEPARATOR)
        key = key.strip()
        if not key:
            continue
        try:
            parsed[key] = max(0, int(raw.strip()))
        except ValueError:
            continue
    return parsed


@MetricRegistry.register("relay_fuse")
class RelayFuseMetric(MetricCalculatorProtocol):
    """接力熔断统计：输出熔断总量、熔断率与真实失败数"""

    @property
    def name(self) -> str:
        return "relay_fuse"

    def compute(self, text: str, raw_item: Any = None) -> Dict[str, float]:
        summary = _parse_summary(text)
        steps = summary.get("steps", 0)
        fuse_total = summary.get("relay_fuse", 0)
        failures = summary.get("failures", 0)
        rate = (fuse_total / steps) if steps > 0 else 0.0
        return {
            "relay_fuse_total": float(fuse_total),
            "relay_fuse_rate": round(rate, 4),
            "relay_fuse_failures": float(failures),
        }


__all__ = ["RelayFuseMetric"]