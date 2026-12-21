"""日志切片公开入口：文本 / 文件 / 行列表 → LogSlice 列表（零领域依赖）。"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Union

from .models import LogSlice
from .registry import LogSliceStrategyRegistry, RawChunk


def slice_log_lines(
    lines: List[str],
    *,
    log_name: str = "inline_session.log",
    keywords: Optional[Sequence[str]] = None,
    window_radius: int = 8,
    enabled_strategies: Optional[Sequence[str]] = None,
    fallback_all: bool = True,
) -> List[LogSlice]:
    """对已切分的行列表执行子策略链，返回带行号跨度的切片列表"""
    if not lines:
        return []

    kw_list = [k.strip() for k in (keywords or []) if k and k.strip()]
    strategies = LogSliceStrategyRegistry.resolve(enabled_strategies)

    chunks: List[RawChunk] = []
    for fn in strategies:
        chunks.extend(fn(lines, log_name, kw_list, window_radius))

    if not chunks and fallback_all:
        body = "\n".join(f"{ln}: {text}" for ln, text in enumerate(lines, 1))
        chunks = [(f"raw:L1-L{len(lines)}", 1, len(lines), body)]

    return [LogSlice(anchor=anchor, start_line=start, end_line=end, text=text) for anchor, start, end, text in chunks]


def slice_log_text(
    raw_log: str,
    *,
    log_name: str = "inline_session.log",
    keywords: Optional[Sequence[str]] = None,
    window_radius: int = 8,
    enabled_strategies: Optional[Sequence[str]] = None,
    fallback_all: bool = True,
) -> List[LogSlice]:
    """纯内存日志字符串切片（日志代理 / 根因定位场景直接可用）"""
    return slice_log_lines(
        (raw_log or "").splitlines(),
        log_name=log_name,
        keywords=keywords,
        window_radius=window_radius,
        enabled_strategies=enabled_strategies,
        fallback_all=fallback_all,
    )


def slice_log_file(
    path: Union[str, Path],
    *,
    log_name: str = "",
    keywords: Optional[Sequence[str]] = None,
    window_radius: int = 8,
    enabled_strategies: Optional[Sequence[str]] = None,
    fallback_all: bool = True,
    encoding: str = "utf-8",
) -> List[LogSlice]:
    """读取本地日志文件并切片（编码不兼容时返回空列表，交由上层降级）"""
    file_path = Path(path)
    try:
        content = file_path.read_text(encoding=encoding)
    except UnicodeDecodeError:
        return []
    return slice_log_text(
        content,
        log_name=log_name or file_path.name,
        keywords=keywords,
        window_radius=window_radius,
        enabled_strategies=enabled_strategies,
        fallback_all=fallback_all,
    )


def render_slices(slices: Sequence[LogSlice], separator: str = "\n\n") -> str:
    """把切片列表拼成单段诊断正文（可直接作为 LLM / 根因引擎输入）"""
    return separator.join(item.text for item in slices)