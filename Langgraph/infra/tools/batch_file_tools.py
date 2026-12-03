# infra/tools/batch_file_tools.py
import asyncio
import logging
import re
from pathlib import Path
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)

_MAX_BATCH_READ_CHARS = 48_000
_MAX_BATCH_WRITE_FILES = 30
_IGNORED_DIR_NAMES = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"}


class _ReadMultipleFilesInput(BaseModel):
    paths: List[str] = Field(
        description=(
            "要批量读取的目标文件路径列表。"
            "读取多个文件时必须优先使用此工具一次性传入，严禁通过循环调用 read_file 或 run_shell(type/cat) 逐个读取。"
        )
    )
    max_chars_per_file: int = Field(
        default=3500,
        ge=500,
        le=16000,
        description="单个文件最大读取字符数，超出部分自动截断（默认 3500）",
    )


class _GrepSearchInput(BaseModel):
    pattern: str = Field(description="要搜索的正则表达式或关键词（忽略大小写）")
    path: str = Field(default=".", description="搜索的目标目录路径（支持相对路径或白名单内绝对路径）")
    glob: str = Field(default="*.md", description="文件名通配符过滤，例如 *.md、*.py、*.yml")
    max_results: int = Field(default=30, ge=1, le=100, description="最多返回的匹配行条数")

class _FileWriteItem(BaseModel):
    path: str = Field(description="目标文件写入路径（须位于允许的工作区白名单内）")
    content: str = Field(description="要写入的完整 UTF-8 文本内容")


class _WriteMultipleFilesInput(BaseModel):
    files: List[_FileWriteItem] = Field(
        min_length=1,
        max_length=_MAX_BATCH_WRITE_FILES,
        description="要批量写入的文件列表（每项包含 path 与 content）",
    )

@ToolProviderCatalog.register_provider(
    provider_id="batch_file_tools",
    priority=20,
)
class BatchFileToolProvider:
    """
    批量文件读取与跨文件检索工具集（read_multiple_files / grep_search）：
    解决大模型逐个文件串行读取导致的 N+1 LLM 往返耗时问题。
    """

    def __init__(
        self,
        allowed_roots: Optional[Sequence[str | Path]] = None,
        allowed_agents: Optional[Sequence[str]] = None,
        require_approval_for_writes: bool = False,        
    ) -> None:
        raw_roots = allowed_roots or [Path.cwd()]
        self._roots: List[Path] = [Path(r).resolve() for r in raw_roots if str(r).strip()]
        if not self._roots:
            self._roots = [Path.cwd().resolve()]

        self._allowed_agents: Optional[set[str]] = (
            set(allowed_agents) if allowed_agents is not None else None
        )
        self._require_approval = require_approval_for_writes

    async def _write_multiple_files(self, files: List[_FileWriteItem]) -> str:
        if not files:
            return "参数错误: files 列表不能为空"

        def _batch_write() -> str:
            results: List[str] = []
            for item in files:
                try:
                    target = self._resolve_safe_path(item.path)
                except PermissionError as exc:
                    results.append(f"❌ {item.path}: {exc}")
                    continue

                if target.exists() and target.is_dir():
                    results.append(f"❌ {item.path}: 写入失败，目标路径是已存在的目录")
                    continue

                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(item.content, encoding="utf-8")
                    results.append(f"✅ {target} ({len(item.content)} 字符)")
                except Exception as exc:
                    results.append(f"❌ {item.path}: 写入异常 ({exc})")

            return "\n".join(results)

        return await asyncio.to_thread(_batch_write)

    def _resolve_safe_path(self, raw_path: str) -> Path:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = self._roots[0] / candidate
        resolved = candidate.resolve()

        for root in self._roots:
            try:
                resolved.relative_to(root)
                return resolved
            except ValueError:
                continue

        allowed_str = ", ".join(str(r) for r in self._roots)
        raise PermissionError(
            f"[SECURITY] 拒绝越权路径访问: '{raw_path}' 不在允许的工作区白名单内 ({allowed_str})"
        )

    async def _read_multiple_files(
        self,
        paths: List[str],
        max_chars_per_file: int = 3500,
    ) -> str:
        if not paths:
            return "参数错误: paths 列表不能为空"

        def _batch_read() -> str:
            chunks: List[str] = []
            total_chars = 0

            for raw_path in paths:
                try:
                    target = self._resolve_safe_path(raw_path)
                except PermissionError as exc:
                    chunks.append(f"=== {raw_path} ===\n{exc}")
                    continue

                if not target.is_file():
                    chunks.append(f"=== {raw_path} ===\n[跳过：文件不存在或不是文件]")
                    continue

                try:
                    content = target.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    chunks.append(f"=== {raw_path} ===\n[跳过：非 UTF-8 文本格式]")
                    continue

                if len(content) > max_chars_per_file:
                    content = (
                        content[:max_chars_per_file]
                        + f"\n... [单文件超长已截断，仅展示前 {max_chars_per_file} 字符]"
                    )

                block = f"=== {raw_path} ===\n{content}"
                if total_chars + len(block) > _MAX_BATCH_READ_CHARS:
                    chunks.append(
                        f"\n... [达到批量总上限 {_MAX_BATCH_READ_CHARS} 字符，剩余 {len(paths) - len(chunks)} 个文件已省略，请分批传入]"
                    )
                    break

                chunks.append(block)
                total_chars += len(block)

            return "\n\n".join(chunks)

        return await asyncio.to_thread(_batch_read)

    async def _grep_search(
        self,
        pattern: str,
        path: str = ".",
        glob: str = "*.md",
        max_results: int = 30,
    ) -> str:
        try:
            target_dir = self._resolve_safe_path(path)
        except PermissionError as exc:
            return str(exc)

        if not target_dir.is_dir():
            return f"目录不存在: {path}"

        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            return f"正则表达式语法错误: {exc}"

        def _search() -> str:
            matches: List[str] = []
            for file_path in sorted(target_dir.rglob(glob)):
                if not file_path.is_file():
                    continue
                if any(part in _IGNORED_DIR_NAMES for part in file_path.parts):
                    continue
                try:
                    rel_path = file_path.relative_to(self._roots[0])
                    lines = file_path.read_text(encoding="utf-8").splitlines()
                except (UnicodeDecodeError, ValueError):
                    continue

                for line_no, line in enumerate(lines, start=1):
                    if regex.search(line):
                        matches.append(f"{rel_path}:{line_no}: {line.strip()[:200]}")
                        if len(matches) >= max_results:
                            return "\n".join(matches) + f"\n... [已达到最大返回条数 {max_results}]"

            return "\n".join(matches) if matches else f"未找到匹配 '{pattern}' 的内容。"

        return await asyncio.to_thread(_search)

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                coroutine=self._read_multiple_files,
                name="builtin__read_multiple_files",
                description=(
                    "批量读取多个文本文件的内容。当需要查看 2 个及以上文件（如历史检查记录、多个知识库文档）时，"
                    "必须优先调用此工具一次性传入所有路径，严禁循环逐个读取。"
                ),
                args_schema=_ReadMultipleFilesInput,
            ),
            StructuredTool.from_function(
                coroutine=self._grep_search,
                name="builtin__grep_search",
                description=(
                    "在指定目录下按通配符递归检索包含指定关键词或正则的代码/文档行，返回匹配的文件路径和行号。"
                    "比逐个打开文件排查高效得多。"
                ),
                args_schema=_GrepSearchInput,
            ),
            StructuredTool.from_function(
                coroutine=self._write_multiple_files,
                name="builtin__write_multiple_files",
                description=(
                    "一次性批量创建或覆盖多个 UTF-8 文本文件（自动递归创建缺失的父目录，"
                    "支持隐藏配置文件、Markdown、代码等任意文本文件）。当需要写入 2 个及以上文件时优先使用。"
                ),
                args_schema=_WriteMultipleFilesInput,
                metadata={"requires_approval": self._require_approval},
            ),

        ]
