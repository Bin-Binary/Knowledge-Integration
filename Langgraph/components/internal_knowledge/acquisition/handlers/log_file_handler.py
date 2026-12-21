"""日志文件采集处理器：仅做 URI 解析与域契约适配，切片算法由 components.log_slicing 提供。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import List, Optional, Sequence

from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import generate_info_id, resolve_local_uri_path
from components.log_slicing import LogSlice, slice_log_file, slice_log_text


def _slices_to_informations(
    slices: Sequence[LogSlice],
    base_uri: SourceURI,
    rel_path: str,
    cognizer_id: str,
) -> List[Information]:
    """域契约适配：LogSlice -> 带行号坐标与确定性 info_id 的 Information"""
    results: List[Information] = []
    for idx, item in enumerate(slices):
        source_uri = SourceURI(
            scheme=base_uri.scheme,
            location=base_uri.location,
            revision=base_uri.revision,
            subpath=base_uri.subpath,
            anchor=item.line_span,
        )
        info_id = generate_info_id(source_uri, slice_identity=f"{item.anchor}:{idx}")
        results.append(
            Information(
                info_id=info_id,
                information=f"# Log: {rel_path} ({item.anchor})\n\n{item.text}",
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

        rel_path = uri.subpath or file_path.name
        slices = await asyncio.to_thread(
            slice_log_file,
            file_path,
            log_name=rel_path,
            keywords=self._parse_keywords(uri),
            window_radius=self._window_radius,
            enabled_strategies=self._enabled_strategies,
        )
        return _slices_to_informations(slices, uri, rel_path, self.__class__.__name__)


def slice_raw_log_to_informations(
    raw_log: str,
    *,
    log_name: str = "inline_session.log",
    keywords: Optional[Sequence[str]] = None,
    window_radius: int = 8,
    enabled_strategies: Optional[Sequence[str]] = None,
    fallback_all: bool = True,
) -> List[Information]:
    """纯内存日志字符串直接转 Information 列表（切片算法复用 log_slicing）"""
    slices = slice_log_text(
        raw_log,
        log_name=log_name,
        keywords=keywords,
        window_radius=window_radius,
        enabled_strategies=enabled_strategies,
        fallback_all=fallback_all,
    )
    clean_name = log_name.lstrip("/") or "inline_session.log"
    base_uri = SourceURI(scheme=SourceScheme.CHAT, location=f"inline-logs/{clean_name}")
    return _slices_to_informations(slices, base_uri, clean_name, "LogTextSlicer")