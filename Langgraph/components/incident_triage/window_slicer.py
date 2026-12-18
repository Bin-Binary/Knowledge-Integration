"""Stateless error-anchor sliding-window slicer for raw log pre-filtering."""

from __future__ import annotations

import re
from typing import List, Sequence, Tuple

_ERROR_ANCHOR = re.compile(r"(?i)\b(ERROR|FAILED|Exception)\b")


def slice_error_windows(
    raw_log: str,
    noise_patterns: Sequence[re.Pattern[str]] = (),
    window_radius: int = 10,
) -> List[Tuple[int, str]]:
    """Return *(original_1based_line_no, line_text)* pairs around error anchors.

    1. Split into lines, skip noise, keep original 1-based line numbers.
    2. Find anchors matching ``ERROR|FAILED|Exception`` in valid lines.
    3. Expand each anchor to ``[i-radius, i+radius]`` closed intervals and merge.
    4. If no anchor found, return all valid lines (zero miss fallback).
    """
    valid_lines: List[Tuple[int, str]] = []
    for number, raw in enumerate(raw_log.splitlines(), 1):
        if any(noise.search(raw) for noise in noise_patterns):
            continue
        valid_lines.append((number, raw))

    if not valid_lines:
        return []

    anchor_indices = [
        idx
        for idx, (_, text) in enumerate(valid_lines)
        if _ERROR_ANCHOR.search(text)
    ]
    if not anchor_indices:
        return list(valid_lines)

    n = len(valid_lines)
    intervals: List[List[int]] = []
    for i in anchor_indices:
        lo = max(0, i - window_radius)
        hi = min(n - 1, i + window_radius)
        if intervals and lo <= intervals[-1][1] + 1:
            intervals[-1][1] = max(intervals[-1][1], hi)
        else:
            intervals.append([lo, hi])

    result: List[Tuple[int, str]] = []
    for lo, hi in intervals:
        result.extend(valid_lines[lo : hi + 1])
    return result
