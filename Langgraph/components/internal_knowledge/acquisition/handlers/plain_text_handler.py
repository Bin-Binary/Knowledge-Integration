# internal_knowledge/acquisition/plain_text_handler.py
"""纯文本文件采集处理器：FILE 协议通配兜底，切片算法复用 direct_source 的确定性切块。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import List

from components.internal_knowledge.acquisition.direct_source import (
    build_informations,
    split_text_blocks,
)
from components.internal_knowledge.acquisition.locator_expansion import BINARY_SUFFIXES
from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import resolve_local_uri_path
from infra.exceptions import KnowledgePipelineError


@AcquisitionPluginRegistry.register(
    "plain_text",
    routes=[(SourceScheme.FILE, "*")],
)
class PlainTextHandler:
    """单文件纯文本采集处理器（目录批量展开由 CompositeKnowledgeAcquirer 统一前置完成）"""

    def __init__(self, workspace_root: str | Path = ".", chunk_chars: int = 800) -> None:
        self._workspace_root = Path(workspace_root).resolve()
        self._chunk_chars = chunk_chars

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
                user_friendly_hint="请改传目录下的具体文本文件路径。",
            )
        if not file_path.exists():
            raise FileNotFoundError(f"目标文本文件不存在: {file_path}")
        if file_path.suffix.lower() in BINARY_SUFFIXES:
            raise KnowledgePipelineError(
                message=f"二进制文件无文字层，无法直接切片: {file_path}",
                stage="acquisition",
                user_friendly_hint="PDF/图片等扫描件请先 OCR 转为纯文本，再使用直通投料。",
            )

        text = await asyncio.to_thread(file_path.read_text, "utf-8", "ignore")
        blocks = split_text_blocks(text, chunk_chars=self._chunk_chars)
        if not blocks:
            raise KnowledgePipelineError(
                message=f"文本文件未切出有效切片: {file_path}",
                stage="acquisition",
                user_friendly_hint="该文件可能为空或仅有空白字符。",
            )
        return build_informations(
            blocks,
            source=self._relative(file_path),
            cognizer_id=self.__class__.__name__,
        )
