"""日志文件采集处理器：统一 I/O 与后处理，调度 log_slice_strategies 子策略。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import List, Optional, Sequence

from components.internal_knowledge.acquisition.handlers.log_slice_strategies import (
    LogSliceStrategyRegistry,
    RawChunk,
)
from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import generate_info_id, resolve_local_uri_path


def _chunks_to_informations(
    chunks: Sequence[RawChunk],
    base_uri: SourceURI,
    rel_path: str,
    cognizer_id: str,
) -> List[Information]:
    """统一后处理：将 RawChunk 列表封装为带行号坐标与确定性 info_id 的 Information 列表"""
    results: List[Information] = []
    for idx, (anchor_name, start_line, end_line, text) in enumerate(chunks):
        line_anchor = f"L{start_line}-L{end_line}"
        source_uri = SourceURI(
            scheme=base_uri.scheme,
            location=base_uri.location,
            revision=base_uri.revision,
            subpath=base_uri.subpath,
            anchor=line_anchor,
        )
        info_id = generate_info_id(source_uri, slice_identity=f"{anchor_name}:{idx}")
        results.append(
            Information(
                info_id=info_id,
                information=f"# Log: {rel_path} ({anchor_name})\n\n{text}",
                cognizer_id=cognizer_id,
                topic="error_log",
                source=source_uri,
            )
        )
    return results


@AcquisitionPluginRegistry.register(
    "log_file",
    routes=[(SourceScheme.FILE, ".log"), (SourceScheme.REPO, ".log")],
)
class LogFileHandler:
    """日志文件采集处理器（支持 enabled_strategies 按名裁剪子策略）"""

    def __init__(
        self,
        workspace_root: str | Path = ".",
        window_radius: int = 8,
        enabled_strategies: Optional[Sequence[str]] = None,
    ) -> None:
        self._workspace_root = Path(workspace_root).resolve()
        self._window_radius = window_radius
        self._enabled_strategies = enabled_strategies

    @staticmethod
    def _parse_keywords(uri: SourceURI) -> List[str]:
        anchor = (uri.anchor or "").strip()
        if anchor.startswith("kw="):
            return [k.strip() for k in anchor[3:].split(",") if k.strip()]
        return []

    async def fetch_and_slice(
        self, uri: SourceURI, envelope: PipelineEnvelope
    ) -> List[Information]:
        _ = envelope
        file_path = resolve_local_uri_path(uri, workspace_root=self._workspace_root)
        if not file_path.exists():
            raise FileNotFoundError(f"目标日志文件不存在: {file_path}")

        try:
            content = await asyncio.to_thread(file_path.read_text, encoding="utf-8")
        except UnicodeDecodeError:
            return []

        lines = content.splitlines()
        if not lines:
            return []

        rel_path = uri.subpath or file_path.name
        keywords = self._parse_keywords(uri)
        strategies = LogSliceStrategyRegistry.resolve(self._enabled_strategies)

        chunks: List[RawChunk] = []
        for fn in strategies:
            chunks.extend(fn(lines, rel_path, keywords, self._window_radius))

        return _chunks_to_informations(chunks, uri, rel_path, self.__class__.__name__)


def slice_raw_log_to_informations(
    raw_log: str,
    *,
    log_name: str = "inline_session.log",
    keywords: Optional[Sequence[str]] = None,
    window_radius: int = 8,
    enabled_strategies: Optional[Sequence[str]] = None,
    fallback_all: bool = True,
) -> List[Information]:
    """纯内存日志字符串直接转 Information 列表（复用 LogSliceStrategyRegistry 子策略）"""
    lines = (raw_log or "").splitlines()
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

    clean_name = log_name.lstrip("/") or "inline_session.log"
    base_uri = SourceURI(scheme=SourceScheme.CHAT, location=f"inline-logs/{clean_name}")
    return _chunks_to_informations(chunks, base_uri, clean_name, "LogTextSlicer")
