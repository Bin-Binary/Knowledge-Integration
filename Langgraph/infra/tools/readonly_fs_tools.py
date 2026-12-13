# infra/tools/readonly_fs_tools.py
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.backends.filesystem import GuardedFilesystemBackend
from infra.backends.permissions import WorkspacePathGuard
from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)


class _LsInput(BaseModel):
    path: str = Field(default="/", description="要列出目录内容的虚拟路径（以 '/' 开头，如 '/skills/okl-authoring'）")


class _ReadFileInput(BaseModel):
    file_path: str = Field(description="要读取的虚拟文件路径（以 '/' 开头，如 '/skills/okl-authoring/registry.yaml'）")
    offset: int = Field(default=0, ge=0, description="起始行偏移（0-based）")
    limit: int = Field(default=300, ge=1, le=1000, description="读取的最大行数")


class _GlobInput(BaseModel):
    pattern: str = Field(description="Glob 匹配模式（如 '**/*.md' 或 '*.py'）")
    path: str = Field(default="/", description="搜索起始虚拟目录路径（以 '/' 开头）")


class _GrepInput(BaseModel):
    pattern: str = Field(description="正则表达式匹配模式")
    path: str = Field(default="/", description="检索目标虚拟目录或文件路径")
    glob: Optional[str] = Field(default=None, description="可选文件名过滤（如 '*.md'）")


@ToolProviderCatalog.register_provider(
    provider_id="readonly_workspace_fs_tools",
    priority=25,
)
class ReadOnlyWorkspaceToolProvider:
    """面向全局 Planner 的纯粹只读工作区文件探针（底层复用 GuardedFilesystemBackend，物理隔离写操作）"""

    def __init__(
        self,
        workspace_root: Optional[str | Path] = None,
        allowed_roots: Optional[Sequence[str | Path]] = None,
        readonly_fs_allowed_agents: Optional[Sequence[str]] = ("plan_governor",),
    ) -> None:
        primary = Path(workspace_root).resolve() if workspace_root else Path.cwd().resolve()
        roots: List[Path] = [primary]
        if allowed_roots:
            for r in allowed_roots:
                resolved = Path(r).resolve()
                if resolved not in roots:
                    roots.append(resolved)

        guard = WorkspacePathGuard(roots)
        self._backend = GuardedFilesystemBackend(root_dir=primary, guard=guard, virtual_mode=True)
        self._allowed_agents = (
            set(readonly_fs_allowed_agents) if readonly_fs_allowed_agents is not None else None
        )

    async def _ls(self, path: str = "/") -> str:
        infos = await asyncio.to_thread(self._backend.ls_info, path)
        if not infos:
            return f"目录为空或不存在: {path}"
        entries = [
            f"{info['path']}/" if info.get("is_dir") else info["path"]
            for info in infos
        ]
        return "\n".join(entries)

    async def _read_file(self, file_path: str, offset: int = 0, limit: int = 300) -> str:
        res = await asyncio.to_thread(self._backend.read, file_path, offset, limit)
        if getattr(res, "error", None):
            return f"[READ_ERROR] {res.error}"
        for attr in ("content", "output", "text"):
            val = getattr(res, attr, None)
            if val is not None:
                return str(val)
        return str(res)

    async def _glob(self, pattern: str, path: str = "/") -> str:
        infos = await asyncio.to_thread(self._backend.glob_info, pattern, path)
        if not infos:
            return "No files found"
        return "\n".join(info["path"] for info in infos)

    async def _grep(self, pattern: str, path: str = "/", glob: Optional[str] = None) -> str:
        matches = await asyncio.to_thread(self._backend.grep_raw, pattern, path, glob)
        if isinstance(matches, str):
            return matches
        if not matches:
            return "No matches found"
        return "\n".join(f"{m['path']}:{m['line']}: {m['text']}" for m in matches[:200])

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                coroutine=self._ls,
                name="ls",
                description="列出工作区指定虚拟路径下的文件与子目录（路径以 '/' 开头）。",
                args_schema=_LsInput,
            ),
            StructuredTool.from_function(
                coroutine=self._read_file,
                name="read_file",
                description="只读读取工作区文件（如 Skill 子目录的 references/*.md、registry.yaml 或源码目录说明）。",
                args_schema=_ReadFileInput,
            ),
            StructuredTool.from_function(
                coroutine=self._glob,
                name="glob",
                description="按通配符模式查找工作区内的文件路径。",
                args_schema=_GlobInput,
            ),
            StructuredTool.from_function(
                coroutine=self._grep,
                name="grep",
                description="在工作区指定目录下按正则搜索文本或符号引用。",
                args_schema=_GrepInput,
            ),
        ]
