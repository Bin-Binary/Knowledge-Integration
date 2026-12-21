"""基于 SPEC v1.1 的 L0-L4 诊断切片策略（业务型全保留 + 完整堆栈 + INFO 级依赖上下文关联）。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from ..models import LogRecord
from ..records import _TS_STRIP_RE, normalize_signature, parse_atomic_records
from ..registry import LogSliceStrategyRegistry, RawChunk

_ERROR_RECORD = re.compile(
    r"(?i)(?:"
    r"(?:^|[\s\[\(:])(?:ERROR|FATAL|CRITICAL|SEVERE)\b\s*[:\]\)]"
    r"|\b(?:fatal error|fatal:|undefined reference|segmentation fault|compilation terminated|build failed)\b"
    r"|\b(?:Traceback \(most recent call last\)|[A-Za-z_]+(?:Exception|Error):)"
    r")"
)
_NOISE_RECORD = re.compile(
    r"(?i)(?:"
    r"^(?:\[[^\]]+\]\s*)?\+\s"
    r"|^(?:\[[^\]]+\]\s*)?\+{4,}\s*\(\d+s\)"
    r"|\becho\s+(?:>&\d+\s+)?['\"].*(?:Kernel configuration is invalid|internal error:)"
    r")"
)
_EXIT_TYPE_RE = re.compile(
    r"(?i)\b(?:exit code|exit status|timeout|culminated|circuit|failed to complete this step|error message is empty)\b"
)
_ENV_DEP_INFO_RE = re.compile(
    r"(?i)(?:Start to download|download success|Upgrade .* version|CMPT|manifest>|artifact|third_party)"
)


def _classify_error(text: str) -> str:
    return "出口型(Exit)" if _EXIT_TYPE_RE.search(text) else "业务/环境型(Business)"


def _extract_env_context(records: List[LogRecord], limit: int = 12) -> List[str]:
    """L2 跨级别关联：提取 INFO 级依赖拉取/组件版本变更关键锚点，补齐环境基线盲区"""
    seen = set()
    anchors: List[str] = []
    for rec in records:
        if "[INFO" not in rec.header and "INFO:" not in rec.header:
            continue
        body = _TS_STRIP_RE.sub("", rec.header).strip()
        if not _ENV_DEP_INFO_RE.search(body):
            continue
        norm_key = re.sub(r"\d+\.\d+(?:\.\d+)*", "<VER>", body)[:80]
        if norm_key not in seen:
            seen.add(norm_key)
            anchors.append(f"- [L{rec.line_no}] {body[:160]}")
            if len(anchors) >= limit:
                break
    return anchors


@LogSliceStrategyRegistry.register("error_window")
def extract_spec_diagnostic_chunks(
    lines: List[str],
    rel_path: str,
    keywords: Sequence[str],
    window_radius: int,
) -> List[RawChunk]:
    if keywords:
        return []

    records, l0_stats = parse_atomic_records(lines)
    if not records:
        return []

    clusters: Dict[str, Dict[str, Any]] = {}
    error_record_count = 0
    for idx, rec in enumerate(records):
        full_text = rec.full_text
        if _NOISE_RECORD.search(rec.header) or not _ERROR_RECORD.search(full_text):
            continue
        error_record_count += 1
        sig = normalize_signature(rec)
        if sig not in clusters:
            pre_start = max(0, idx - max(4, window_radius))
            pre_ctx = [f"    {records[p].line_no}: {records[p].header}" for p in range(pre_start, idx)]
            clusters[sig] = {
                "first_record": rec,
                "pre_context": pre_ctx,
                "count": 1,
                "category": _classify_error(full_text),
            }
        else:
            clusters[sig]["count"] += 1

    if not clusters:
        return []

    # 1. Card 0: L0/L3 量化画像 + L2 环境依赖基线 + L4 错误签名台账
    env_lines = _extract_env_context(records, limit=12)
    summary_lines = [
        f"## L0/L3 量化画像 ({rel_path})",
        f"- 规模构成: 总行 {l0_stats['total_lines']} | 记录行 {l0_stats['record_lines']} | 续行 {l0_stats['continuation_lines']} ({l0_stats['continuation_ratio']}) | 重复倍数 {l0_stats['duplication_factor']}",
        f"- 异常收敛: 有效错误记录 {error_record_count} 条 -> 归并为 {len(clusters)} 类独立签名",
        "\n## L2 环境与依赖版本基线（INFO 级关键锚点，用于交叉排查版本不匹配）",
        *(env_lines or ["- 未检测到显著依赖版本变更记录"]),
        "\n## L4 错误签名时间线台账（按首次出现排序，首条即首要嫌疑根因）",
    ]
    items = list(clusters.items())
    for rank, (sig, info) in enumerate(items, 1):
        rec: LogRecord = info["first_record"]
        summary_lines.append(f"{rank}. [首现 L{rec.line_no}] [{info['category']}] (x{info['count']}) {sig}")

    chunks: List[RawChunk] = [
        ("spec_summary:L1-L" + str(len(lines)), 1, len(lines), "\n".join(summary_lines))
    ]

    # 2. 详情卡片策略：业务/环境型(Business) 全部保留，出口型(Exit) 仅保留首条代表，杜绝挤占
    selected = []
    exit_added = False
    for sig, info in items:
        if info["category"].startswith("业务"):
            selected.append((sig, info))
        elif not exit_added:
            selected.append((sig, info))
            exit_added = True

    for sig, info in selected:
        rec = info["first_record"]
        body_parts = [
            f"【签名分类】{info['category']} | 累计出现 {info['count']} 次 | 首次触发 L{rec.line_no}-L{rec.end_line}",
            *info["pre_context"],
            rec.render(max_chars=2600),
        ]
        chunks.append(
            (
                f"sig_cluster:L{rec.line_no}-L{rec.end_line}(x{info['count']})",
                rec.line_no,
                rec.end_line,
                "\n".join(body_parts),
            )
        )

    return chunks