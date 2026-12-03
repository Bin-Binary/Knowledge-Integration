# /infra/tools/builtin_tools.py
import subprocess
import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)

_MAX_READ_CHARS = 32_000
_MAX_SHELL_OUTPUT = 24_000
_SHELL_TIMEOUT_SEC = 60.0
_IGNORED_DIR_NAMES = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"}


class _ListDirInput(BaseModel):
    path: str = Field(
        default=".",
        description="目标目录路径（支持相对于主工作区的路径或白名单内的绝对路径）",
    )
    max_depth: int = Field(
        default=2,
        ge=1,
        le=5,
        description="最大递归遍历深度（1~5）",
    )


class _ReadFileInput(BaseModel):
    path: str = Field(description="目标文件路径（须位于允许的工作区白名单内）")
    start_line: int = Field(default=1, ge=1, description="起始行号（从 1 开始）")
    end_line: Optional[int] = Field(
        default=None,
        ge=1,
        description="结束行号（包含该行，留空则读至文件末尾）",
    )


class _WriteFileInput(BaseModel):
    path: str = Field(description="目标文件写入路径（须位于允许的工作区白名单内）")
    content: str = Field(description="要写入的完整 UTF-8 文本内容")


class _RunShellInput(BaseModel):
    command: str = Field(description="要执行的 Shell 命令字符串")
    cwd: Optional[str] = Field(
        default=None,
        description="命令执行的工作目录（留空则默认主工作区根目录）",
    )


@ToolProviderCatalog.register_provider(
    provider_id="builtin_sandbox",
    priority=10,
)
class BuiltInToolProvider:
    """
    内置通用沙箱基础工具集（list_dir / read_file / write_file / run_shell）：
    1. 所有文件与工作目录操作均受 allowed_roots 白名单严格约束，彻底防路径穿越与符号链接逃逸；
    2. 全部采用 asyncio.to_thread / 异步子进程实现，零阻塞 FastAPI 事件循环；
    3. write_file 与 run_shell 自动挂载 requires_approval 审批元数据，接入原生 interrupt() 护栏。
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

    def _resolve_safe_path(self, raw_path: str) -> Path:
        """解析路径并强制校验其是否位于 allowed_roots 白名单内"""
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

    async def _list_dir(self, path: str = ".", max_depth: int = 2) -> str:
        try:
            target = self._resolve_safe_path(path)
        except PermissionError as exc:
            return str(exc)

        def _scan_tree() -> str:
            if not target.exists():
                return f"目录不存在: {path}"
            if not target.is_dir():
                return f"目标路径不是目录: {path}"

            lines: List[str] = [f"{target.name}/"]

            def _walk(current: Path, prefix: str, depth: int) -> None:
                if depth > max_depth:
                    return
                try:
                    entries = sorted(
                        current.iterdir(),
                        key=lambda p: (not p.is_dir(), p.name.lower()),
                    )
                except PermissionError:
                    lines.append(f"{prefix}└── [无权限访问]")
                    return

                visible = [
                    e
                    for e in entries
                    if not (e.is_dir() and e.name in _IGNORED_DIR_NAMES)
                ]
                for idx, entry in enumerate(visible):
                    try:
                        entry.resolve().relative_to(target)
                    except ValueError:
                        continue

                    is_last = idx == len(visible) - 1
                    connector = "└── " if is_last else "├── "
                    suffix = "/" if entry.is_dir() else ""
                    lines.append(f"{prefix}{connector}{entry.name}{suffix}")

                    if entry.is_dir() and depth < max_depth:
                        extension = "    " if is_last else "│   "
                        _walk(entry, prefix + extension, depth + 1)

            _walk(target, "", 1)
            output = "\n".join(lines)
            if len(output) > _MAX_READ_CHARS:
                return output[:_MAX_READ_CHARS] + "\n... [输出已截断]"
            return output

        return await asyncio.to_thread(_scan_tree)

    async def _read_file(
        self,
        path: str,
        start_line: int = 1,
        end_line: Optional[int] = None,
    ) -> str:
        try:
            target = self._resolve_safe_path(path)
        except PermissionError as exc:
            return str(exc)

        if end_line is not None and end_line < start_line:
            return f"参数错误: end_line ({end_line}) 不能小于 start_line ({start_line})"

        def _read() -> str:
            if not target.exists():
                return f"文件不存在: {path}"
            if not target.is_file():
                return f"目标路径不是文件: {path}"

            try:
                raw_text = target.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                return f"文件 '{path}' 非 UTF-8 文本格式（可能是二进制文件），拒绝读取。"

            all_lines = raw_text.splitlines()
            total_lines = len(all_lines)
            if total_lines == 0:
                return f"文件 '{path}' 为空 (0 行)。"

            actual_start = min(start_line, total_lines)
            actual_end = min(end_line, total_lines) if end_line is not None else total_lines
            sliced = all_lines[actual_start - 1 : actual_end]

            numbered = "\n".join(
                f"{line_no:>4} | {content}"
                for line_no, content in enumerate(sliced, start=actual_start)
            )
            header = f"[{target.name} | 行 {actual_start}-{actual_end} / 共 {total_lines} 行]\n"
            result = header + numbered

            if len(result) > _MAX_READ_CHARS:
                return (
                    result[:_MAX_READ_CHARS]
                    + f"\n... [内容超过 {_MAX_READ_CHARS} 字符已截断，请缩小 start_line/end_line 分段读取]"
                )
            return result

        return await asyncio.to_thread(_read)

    async def _write_file(self, path: str, content: str) -> str:
        try:
            target = self._resolve_safe_path(path)
        except PermissionError as exc:
            return str(exc)

        def _write() -> str:
            if target.exists() and target.is_dir():
                return f"写入失败: 目标路径 '{path}' 是已存在的目录"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"写入成功: {target} ({len(content)} 字符)"

        return await asyncio.to_thread(_write)

    async def _run_shell(self, command: str, cwd: Optional[str] = None) -> str:
        if not command or not command.strip():
            return "参数错误: command 不能为空"

        # 拦截通过 python -c / powershell Set-Content 写入大段文本的退化行为，强制引导走 builtin__write_file
        cmd_lower = command.lower()
        if len(command) > 600 and (
            ("python" in cmd_lower and "-c" in cmd_lower and ("open(" in cmd_lower or "write_text(" in cmd_lower))
            or "set-content" in cmd_lower
            or "out-file" in cmd_lower
        ):
            return (
                "[TOOL_POLICY] 检测到试图通过 run_shell 拼接长脚本写入文件（易触发转义错误与 Token 膨胀）。"
                "请立即停止该行为！"
            )

        try:
            work_dir = self._resolve_safe_path(cwd) if cwd else self._roots[0]
        except PermissionError as exc:
            return str(exc)

        if not work_dir.is_dir():
            return f"工作目录不存在: {work_dir}"

        def _exec_sync() -> str:
            try:
                # 增加 stdin=subprocess.DEVNULL 防阻塞
                completed = subprocess.run(
                    command,
                    shell=True,
                    cwd=str(work_dir),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=_SHELL_TIMEOUT_SEC,
                )

            except subprocess.TimeoutExpired:
                return f"命令执行超时（已超过 {_SHELL_TIMEOUT_SEC:.0f}s 并强制终止）"
            except Exception as exc:
                logger.exception("[BuiltInToolProvider] Shell 执行异常: %r", exc)
                return f"命令执行异常 ({type(exc).__name__}): {exc}"

            parts = [f"Exit Code: {completed.returncode}"]
            if completed.stdout and completed.stdout.strip():
                parts.append(f"--- STDOUT ---\n{completed.stdout.rstrip()}")
            if completed.stderr and completed.stderr.strip():
                parts.append(f"--- STDERR ---\n{completed.stderr.rstrip()}")

            combined = "\n".join(parts)
            if len(combined) > _MAX_SHELL_OUTPUT:
                return combined[:_MAX_SHELL_OUTPUT] + "\n... [输出已截断]"
            return combined

        return await asyncio.to_thread(_exec_sync)


    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        """返回指定 Agent 授权的内置沙箱工具列表"""
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        write_meta: Dict[str, Any] = {"requires_approval": self._require_approval}
        return [
            StructuredTool.from_function(
                coroutine=self._list_dir,
                name="builtin__list_dir",
                description="列出指定工作区目录下的子目录与文件树结构（只读）。",
                args_schema=_ListDirInput,
            ),
            StructuredTool.from_function(
                coroutine=self._read_file,
                name="builtin__read_file",
                description="读取指定工作区文件的文本内容，支持按行号区间分段读取（只读）。",
                args_schema=_ReadFileInput,
            ),
            StructuredTool.from_function(
                coroutine=self._write_file,
                name="builtin__write_file",
                description=(
                    "向工作区指定路径写入完整 UTF-8 文本内容（自动创建缺失的父目录，"
                    "支持新建或覆盖包括 `.gitignore`、配置、代码、Markdown 在内的任意文本文件，无需通过 Shell 转义）。"
                ),
                args_schema=_WriteFileInput,
                metadata=write_meta,
            ),
            StructuredTool.from_function(
                coroutine=self._run_shell,
                name="builtin__run_shell",
                description=(
                    "在工作区白名单内执行受控 Shell 命令（适用于运行测试、编译构建、依赖检查等系统级操作，禁止用于读取或写入文件内容）。"
                ),
                args_schema=_RunShellInput,
                metadata=write_meta,
            ),
        ]
