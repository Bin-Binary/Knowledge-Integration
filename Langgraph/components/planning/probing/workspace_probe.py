# components/planning/probing/workspace_probe.py
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from components.planning.probing.registry import GovernorProbeRegistry
from infra.backends.factory import BackendFactory
from infra.backends.permissions import WorkspacePathGuard

class _ListEntriesInput(BaseModel):
    path: str = Field(default="/", description="目标目录路径")

class _FindEntriesInput(BaseModel):
    pattern: str = Field(description="通配符匹配模式")
    path: str = Field(default="/", description="起始检索目录")

class _ReadOverviewInput(BaseModel):
    file_path: str = Field(description="目标结构/规程/索引文档路径")
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=120, ge=1, le=250)

@GovernorProbeRegistry.register("workspace_readonly_probe", priority=10)
class WorkspaceReadonlyProbeProvider:
    """受限只读环境与规程结构探测器（零写权限，仅暴露宏观视图）"""

    def __init__(self, workspace_root: Optional[str] = None) -> None:
        self._workspace_root = workspace_root

    def get_tools(self) -> List[BaseTool]:
        if not self._workspace_root:
            return []

        primary_root = Path(self._workspace_root).resolve()
        guard = WorkspacePathGuard([primary_root])
        backend = BackendFactory.create(
            profile="local_sandbox",
            workspace_root=self._workspace_root,
            enable_shell=False,
        )

        def _to_virtual(resolved: Path) -> str:
            rel = resolved.relative_to(primary_root).as_posix()
            return "/" if rel == "." else f"/{rel}"

        def _list_entries(path: str = "/") -> str:
            try:
                target = guard.resolve_and_validate(path, operation="list")
                if not target.is_dir():
                    return f"(目录 '{path}' 不存在)"
                entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
                if not entries:
                    return f"(目录 '{path}' 为空)"
                lines: List[str] = []
                for entry in entries[:80]:
                    vpath = _to_virtual(entry) + ("/" if entry.is_dir() else "")
                    lines.append(f"{'[DIR] ' if entry.is_dir() else '[FILE]'} {vpath}")
                return "\n".join(lines)
            except (PermissionError, ValueError, OSError) as exc:
                return f"(目录 '{path}' 不可访问: {exc})"

        def _find_entries(pattern: str, path: str = "/") -> str:
            try:
                target = guard.resolve_and_validate(path, operation="search")
                if not target.is_dir():
                    return f"(目录 '{path}' 不存在)"
                matched = sorted(target.glob(pattern))
                if not matched:
                    return f"(在 '{path}' 下未匹配到 '{pattern}')"
                lines: List[str] = []
                for entry in matched[:60]:
                    try:
                        guard.resolve_and_validate(_to_virtual(entry), operation="read")
                        lines.append(_to_virtual(entry) + ("/" if entry.is_dir() else ""))
                    except (PermissionError, ValueError):
                        continue
                return "\n".join(lines) if lines else f"(在 '{path}' 下未匹配到 '{pattern}')"
            except (PermissionError, ValueError, OSError) as exc:
                return f"(检索失败: {exc})"

        def _read_overview(file_path: str, offset: int = 0, limit: int = 120) -> str:
            res = backend.read(file_path, offset=offset, limit=limit)
            if getattr(res, "error", None):
                return f"Error: {res.error}"
            return str(getattr(res, "content", ""))

        return [
            StructuredTool.from_function(
                func=_list_entries,
                name="probe__list_entries",
                description="列出指定目录的一级条目结构（只读）",
                args_schema=_ListEntriesInput,
            ),
            StructuredTool.from_function(
                func=_find_entries,
                name="probe__find_entries",
                description="按通配符查找目录或索引文档（只读）",
                args_schema=_FindEntriesInput,
            ),
            StructuredTool.from_function(
                func=_read_overview,
                name="probe__read_overview",
                description="读取规程、配置或目录说明等宏观索引文档前 120 行（只读）",
                args_schema=_ReadOverviewInput,
            ),
        ]
