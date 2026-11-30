# /components/internal_knowledge/acquisition/handlers/python_source_handler.py
import ast
import asyncio
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.acquisition.handlers.py_slice_strategies import (
    PySliceStrategyRegistry,
    RawChunk,
    extract_lines,
)
from components.internal_knowledge.utils import (
    apply_window_bounds,
    generate_info_id,
    resolve_local_uri_path,
)


@AcquisitionPluginRegistry.register(
    "python_source",
    routes=[
        (SourceScheme.FILE, ".py"),
        (SourceScheme.REPO, ".py"),
    ],
)
class PythonSourceHandler:
    """Python 源码采集入口处理器（实现 SourceHandlerProtocol，零继承）：
    解析 AST → 调度子策略筛选高价值节点 → 区间吞并去重 → 相邻语义块聚合 → 统一后处理。
    子策略通过 PySliceStrategyRegistry 自发现注册，可通过 enabled_strategies 按名启停。
    """

    _HEADER_NODE_TYPES = (ast.Import, ast.ImportFrom)

    def __init__(
        self,
        workspace_root: str | Path = ".",
        min_chunk_chars: int = 80,
        max_chars: int = 5500,
        overlap_chars: int = 400,
        target_min_lines: int = 80,
        max_merged_lines: int = 160,
        enabled_strategies: Optional[Sequence[str]] = None,
    ) -> None:
        self._workspace_root = Path(workspace_root).resolve()
        self._min_chunk_chars = min_chunk_chars
        self._max_chars = max_chars
        self._overlap_chars = overlap_chars
        self._target_min_lines = target_min_lines
        self._max_merged_lines = max_merged_lines
        self._strategies = PySliceStrategyRegistry.resolve(enabled_strategies)

    @staticmethod
    def _deduplicate_sub_chunks(raw_chunks: List[RawChunk]) -> List[RawChunk]:
        """区间吞并去重：若切片 B 的行号区间完全被切片 A 包含，则丢弃碎片 B"""
        if not raw_chunks:
            return []
        sorted_chunks = sorted(
            raw_chunks, key=lambda c: (c[1], -(c[2] - c[1]))
        )
        kept: List[RawChunk] = []
        for chunk in sorted_chunks:
            _, start, end, _ = chunk
            if any(k_start <= start and end <= k_end for _, k_start, k_end, _ in kept):
                continue
            kept.append(chunk)
        return kept

    def _coalesce_adjacent_chunks(
        self, chunks: List[RawChunk], lines: List[str]
    ) -> List[RawChunk]:
        """相邻语义块贪心聚合：将零散小函数/常量块合并为 80~160 行的完整逻辑单元"""
        if len(chunks) <= 1:
            return chunks

        merged: List[RawChunk] = [chunks[0]]
        for anchor, start, end, text in chunks[1:]:
            prev_anchor, prev_start, prev_end, _ = merged[-1]
            prev_span = prev_end - prev_start + 1
            combined_span = max(prev_end, end) - prev_start + 1

            # 若当前累计块尚未达到目标最小行数，且合并后不超上限，则直接聚合为连续逻辑块
            if prev_span < self._target_min_lines and combined_span <= self._max_merged_lines:
                new_end = max(prev_end, end)
                base_name = prev_anchor if prev_anchor.startswith("block:") else f"block:{prev_anchor}"
                merged_anchor = f"{base_name}+{anchor}"
                merged_text = extract_lines(lines, prev_start, new_end)
                merged[-1] = (merged_anchor, prev_start, new_end, merged_text)
            else:
                merged.append((anchor, start, end, text))

        return merged

    async def fetch_and_slice(
        self, uri: SourceURI, envelope: PipelineEnvelope
    ) -> List[Information]:
        """实现 SourceHandlerProtocol：异步读取 Python 文件 → AST 解析 → 子策略调度 → 统一后处理"""
        _ = envelope
        file_path = resolve_local_uri_path(uri, workspace_root=self._workspace_root)
        if not file_path.exists():
            raise FileNotFoundError(f"Python 源码路径不存在: {file_path}")

        try:
            source_code = await asyncio.to_thread(file_path.read_text, encoding="utf-8")
        except UnicodeDecodeError:
            return []

        rel_path = uri.subpath or file_path.name
        lines = source_code.splitlines()
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            return []

        header_str = self._build_module_header(tree, lines, rel_path)
        class_sigs = self._build_class_signatures(tree, lines)

        raw_chunks: List[RawChunk] = []
        for strategy_fn in self._strategies:
            raw_chunks.extend(strategy_fn(tree, lines, rel_path))

        return self._post_process(raw_chunks, lines, uri, header_str, class_sigs)

    def _post_process(
        self,
        raw_chunks: List[RawChunk],
        lines: List[str],
        base_uri: SourceURI,
        header_str: str,
        class_sigs: Dict[str, str],
    ) -> List[Information]:
        """统一后处理：子区间去重 → 相邻语义块聚合 → 上下文注入 → 长度过滤 → 窗口切片 → info_id 生成"""
        deduped = self._deduplicate_sub_chunks(raw_chunks)
        coalesced = self._coalesce_adjacent_chunks(deduped, lines)

        results: List[Information] = []
        name_counter: Dict[str, int] = {}

        for anchor, start_line, end_line, text in coalesced:
            full_text = self._inject_context(anchor, text, header_str, class_sigs)

            if len(full_text) < self._min_chunk_chars:
                continue

            name_counter[anchor] = name_counter.get(anchor, 0) + 1
            anchor_seq = name_counter[anchor]

            windows = apply_window_bounds(
                full_text,
                max_chars=self._max_chars,
                overlap_chars=self._overlap_chars,
            )
            for idx, window_text in enumerate(windows):
                line_anchor = (
                    f"L{start_line}-L{end_line}"
                    if idx == 0
                    else f"L{start_line}-L{end_line}:part{idx}"
                )
                source_uri = self._build_slice_source_uri(base_uri, line_anchor)

                parts = [anchor, str(anchor_seq)]
                if idx > 0:
                    parts.append(f"part{idx}")
                slice_id = ":".join(parts)

                info_id = generate_info_id(source_uri, slice_identity=slice_id)
                results.append(
                    Information(
                        info_id=info_id,
                        information=window_text,
                        cognizer_id=self.__class__.__name__,
                        topic="python_source",
                        source=source_uri,
                    )
                )

        return results

    @staticmethod
    def _build_slice_source_uri(base_uri: SourceURI, anchor: str) -> SourceURI:
        if base_uri.scheme == SourceScheme.REPO:
            return SourceURI(
                scheme=base_uri.scheme,
                location=base_uri.location,
                revision=base_uri.revision,
                subpath=base_uri.subpath,
                anchor=anchor,
            )
        return SourceURI(
            scheme=base_uri.scheme,
            location=base_uri.location,
            anchor=anchor,
        )

    def _build_module_header(
        self, tree: ast.Module, lines: List[str], rel_path: str
    ) -> str:
        """提取模块头（docstring + 导入）作为切片上下文前缀"""
        header_end = 0
        for idx, node in enumerate(tree.body):
            is_docstring = (
                idx == 0
                and isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            )
            is_import = isinstance(node, self._HEADER_NODE_TYPES)
            if is_docstring or is_import:
                header_end = node.end_lineno or node.lineno
            else:
                break
        if header_end == 0:
            return f"# File: {rel_path}"
        return f"# File: {rel_path}\n" + "\n".join(lines[:header_end])

    @staticmethod
    def _build_class_signatures(
        tree: ast.Module, lines: List[str]
    ) -> Dict[str, str]:
        """构建类名 → 类签名行的映射，供方法切片上下文注入"""
        sigs: Dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                sigs[node.name] = lines[node.lineno - 1].rstrip()
        return sigs

    @staticmethod
    def _inject_context(
        anchor: str,
        text: str,
        header_str: str,
        class_sigs: Dict[str, str],
    ) -> str:
        """注入上下文前缀：模块头 + 类签名（方法切片携带所属类签名）"""
        prefix = f"{header_str}\n\n"
        if anchor.startswith("method:"):
            class_name = anchor.split(":", 1)[1].split(".", 1)[0]
            class_sig = class_sigs.get(class_name)
            if class_sig:
                prefix += f"{class_sig}\n\n"
        return f"{prefix}{text}"
