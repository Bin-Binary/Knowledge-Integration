"""日志切片独立组件：纯函数式日志结构化，供知识采集与根因定位场景共用。

依赖仅限标准库，任何代理 / 工具可直接 `from components.log_slicing import slice_log_text`，
不触发 internal_knowledge 或 infra 的导入链。
"""
from __future__ import annotations

from .models import LogRecord, LogSlice
from .records import normalize_signature, parse_atomic_records
from .registry import LogSliceStrategyFn, LogSliceStrategyRegistry, RawChunk
from .slicer import render_slices, slice_log_file, slice_log_lines, slice_log_text

__all__ = [
    "LogRecord",
    "LogSlice",
    "LogSliceStrategyFn",
    "LogSliceStrategyRegistry",
    "RawChunk",
    "normalize_signature",
    "parse_atomic_records",
    "render_slices",
    "slice_log_file",
    "slice_log_lines",
    "slice_log_text",
]