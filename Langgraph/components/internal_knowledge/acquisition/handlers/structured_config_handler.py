# internal_knowledge/acquisition/structured_config_handler.py
"""结构化配置文件采集处理器：仅负责协议适配与异步 I/O，切片算法委托给专用纯算子。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import List

from components.internal_knowledge.acquisition.direct_source import build_informations
from components.internal_knowledge.acquisition.handlers.structured_config.slicer import (
    slice_json_text,
)
from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import resolve_local_uri_path
from infra.exceptions import KnowledgePipelineError


@AcquisitionPluginRegistry.register(
    "structured_config",
    routes=[
        (SourceScheme.FILE, ".json"),
        (SourceScheme.REPO, ".json"),
    ],
)
class StructuredConfigHandler:
    """结构化配置文件采集处理器（按语义对象原子切片，杜绝机械滑窗撕裂规则结构）"""

    def __init__(
        self,
        workspace_root: str | Path = ".",
        fallback_chunk_chars: int = 1800,
    ) -> None:
        self._workspace_root = Path(workspace_root).resolve()
        self._fallback_chunk_chars = fallback_chunk_chars

    def _relative(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self._workspace_root).as_posix()
        except ValueError:
            return path.resolve().as_posix()

    async def fetch_and_slice(
        self, uri: SourceURI, envelope: PipelineEnvelope
    ) -> List[Information]:
        _ = envelope
        file_path = resolve_local_uri_path(uri, workspace_root=self._workspace_root)
        if file_path.is_dir():
            raise KnowledgePipelineError(
                message=f"目录未完成逐文件展开，无法作为单文件采集: {file_path}",
                stage="acquisition",
                user_friendly_hint="请改传目录下的具体配置文件路径。",
            )
        if not file_path.exists():
            raise FileNotFoundError(f"目标配置文件不存在: {file_path}")

        raw_text = await asyncio.to_thread(file_path.read_text, "utf-8", "ignore")
        blocks = slice_json_text(
            raw_text, fallback_chunk_chars=self._fallback_chunk_chars
        )
        if not blocks:
            raise KnowledgePipelineError(
                message=f"配置文件未切出有效切片: {file_path}",
                stage="acquisition",
                user_friendly_hint="该配置文件为空或仅有空白字符。",
            )

        return build_informations(
            blocks,
            source=self._relative(file_path),
            cognizer_id=self.__class__.__name__,
        )
