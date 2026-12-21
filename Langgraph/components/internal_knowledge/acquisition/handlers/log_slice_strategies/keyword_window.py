"""动态关键字锚点原子记录切片策略（响应 uri.anchor='kw=...' 透传，零外部窗口函数依赖）。"""
from __future__ import annotations

import re
from typing import List, Sequence

from components.internal_knowledge.acquisition.handlers.log_slice_strategies import (
    LogSliceStrategyRegistry,
    RawChunk,
    normalize_signature,
    parse_atomic_records,
)


@LogSliceStrategyRegistry.register("keyword_window")
def extract_keyword_windows(
    lines: List[str],
    rel_path: str,
    keywords: Sequence[str],
    window_radius: int,
) -> List[RawChunk]:
    _ = rel_path
    tokens = [re.escape(k.strip()) for k in keywords if k and k.strip()]
    if not tokens:
        return []

    records, _ = parse_atomic_records(lines)
    if not records:
        return []

    pattern = re.compile(rf"(?i)({'|'.join(tokens)})")
    grouped = {}
    for idx, rec in enumerate(records):
        full_text = rec.header + ("\n" + "\n".join(t for _, t in rec.continuations) if rec.continuations else "")
        if not pattern.search(full_text):
            continue
        sig = normalize_signature(rec.header)
        if sig not in grouped:
            pre_ctx = [f"    {records[p].line_no}: {records[p].header}" for p in range(max(0, idx - window_radius // 3), idx)]
            grouped[sig] = {"first_record": rec, "pre_context": pre_ctx, "count": 1}
        else:
            grouped[sig]["count"] += 1

    items = list(grouped.items())
    selected = items[:3] + items[-3:] if len(items) > 6 else items
    chunks: List[RawChunk] = []
    seen = set()
    for sig, info in selected:
        if sig in seen:
            continue
        seen.add(sig)
        rec = info["first_record"]
        body = "\n".join([
            f"【关键字匹配聚类】累计出现 {info['count']} 次 | 首次触发 L{rec.line_no}",
            *info["pre_context"],
            rec.render(max_chars=2200),
        ])
        chunks.append((f"kw_cluster:L{rec.line_no}-L{rec.end_line}(x{info['count']})", rec.line_no, rec.end_line, body))
    return chunks
