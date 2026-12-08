# infra/deepagent/middlewares/tool_sanitizer.py
from __future__ import annotations

from pathlib import Path
from typing import Awaitable, Callable, Optional

from langchain.agents.middleware import AgentMiddleware
from langgraph.prebuilt.tool_node import ToolCallRequest

_VIRTUAL_FS_TOOLS: frozenset[str] = frozenset(
    {
        "ls",
        "glob",
        "grep",
        "read_file",
        "write_file",
        "edit_file",
        "delete",
    }
)


def normalize_to_virtual_path(raw_path: str, resolved_ws: Path) -> str:
    """
    将工作区白名单内的物理绝对路径或误加工作区目录名的路径（如 /workspace/ds-build）
    静默归一化为标准虚拟根路径（/ds-build），彻底防止双层 workspace 目录。
    """
    clean = raw_path.strip()
    if not clean or clean == "/":
        return "/"

    root_name = resolved_ws.name

    # 1. 已是虚拟路径（处理 /workspace/ds-build -> /ds-build）
    if clean.startswith("/") and not (len(clean) >= 3 and clean[2] == ":"):
        stripped = clean.lstrip("/")
        if stripped == root_name:
            return "/"
        if stripped.startswith(f"{root_name}/"):
            return "/" + stripped[len(root_name) + 1 :]
        return clean

    # 2. 物理绝对路径
    candidate = Path(clean)
    if candidate.is_absolute():
        try:
            rel = candidate.resolve().relative_to(resolved_ws)
            rel_posix = rel.as_posix()
            return "/" if rel_posix == "." else f"/{rel_posix}"
        except ValueError:
            return raw_path

    # 3. 相对路径（处理 workspace/ds-build -> /ds-build，或 ds-build -> /ds-build）
    normalized = clean.lstrip("./\\").replace("\\", "/")
    if normalized == root_name:
        return "/"
    if normalized.startswith(f"{root_name}/"):
        normalized = normalized[len(root_name) + 1 :]
    return f"/{normalized}" if normalized else "/"


class DeepAgentToolSanitizerMiddleware(AgentMiddleware):
    """
    工具入参自动修复中间件：
    1. 将原生虚拟文件系统工具的物理路径 / 重复根目录前缀静默归一化为 `/xxx`；
    2. 剥离沙箱 `execute` 不支持的 per-command `timeout` 参数，防止无意义报错重试。
    """

    def __init__(self, *, workspace_root: Optional[str] = None) -> None:
        super().__init__()
        self._resolved_ws: Optional[Path] = (
            Path(workspace_root).resolve()
            if workspace_root and str(workspace_root).strip()
            else None
        )

    def _sanitize_tool_request(self, request: ToolCallRequest) -> ToolCallRequest:
        tool_call = request.tool_call
        if not isinstance(tool_call, dict):
            return request

        tool_name = str(tool_call.get("name", ""))
        raw_args = tool_call.get("args")
        if not isinstance(raw_args, dict):
            return request

        args = dict(raw_args)
        changed = False

        if self._resolved_ws is not None and tool_name in _VIRTUAL_FS_TOOLS:
            for key in ("path", "file_path"):
                if isinstance(args.get(key), str):
                    normalized = normalize_to_virtual_path(args[key], self._resolved_ws)
                    if normalized != args[key]:
                        args[key] = normalized
                        changed = True

        if tool_name == "execute" and "timeout" in args:
            args.pop("timeout", None)
            changed = True

        if not changed:
            return request

        return request.override(tool_call={**tool_call, "args": args})

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[object]],
    ) -> object:
        return await handler(self._sanitize_tool_request(request))
