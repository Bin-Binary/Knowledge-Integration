# infra/backends/factory.py
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal, Optional, Sequence

from deepagents.backends import FilesystemBackend, StateBackend
from deepagents.backends.protocol import (
    BackendProtocol,
    EditResult,
    ExecuteResponse,
    FileDownloadResponse,
    FileInfo,
    FileUploadResponse,
    GrepMatch,
    ReadResult,
    SandboxBackendProtocol,
    WriteResult,
)

from infra.backends.permissions import (
    WIKI_THREE_STAGE_RULES,
    PathAccessRule,
    WorkspacePathGuard,
)

logger = logging.getLogger(__name__)

BackendProfile = Literal["ephemeral", "wiki_restricted", "local_sandbox"]

_MAX_SHELL_OUTPUT_CHARS = 24_000
_DEFAULT_SHELL_TIMEOUT_SEC = 60.0


def _find_bash_executable() -> str:
    """跨平台动态查找 bash（Windows 下自动兼容 Git for Windows 自带的 bash.exe）"""
    bash_cmd = shutil.which("bash")
    if bash_cmd:
        return bash_cmd

    if sys.platform == "win32":
        git_cmd = shutil.which("git")
        if git_cmd:
            git_root = Path(git_cmd).resolve().parent.parent
            for candidate in (git_root / "bin" / "bash.exe", git_root / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)

        for env_var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            root = os.environ.get(env_var)
            if not root:
                continue
            base = Path(root) / ("Programs/Git" if env_var == "LocalAppData" else "Git")
            for candidate in (base / "bin" / "bash.exe", base / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)

    return "bash"


def _is_degenerate_file_write_command(command: str) -> bool:
    """
    继承自原 BuiltInToolProvider 的反退化护栏：
    拦截大模型试图通过 Shell 拼接超长内联脚本写文件的行为（易触发转义错误与 Token 膨胀）。
    """
    if len(command) <= 600:
        return False
    cmd_lower = command.lower()
    return (
        ("python" in cmd_lower and "-c" in cmd_lower and ("open(" in cmd_lower or "write_text(" in cmd_lower))
        or "set-content" in cmd_lower
        or "out-file" in cmd_lower
    )


class GuardedFilesystemBackend(FilesystemBackend):
    """
    在 DeepAgents 原生 FilesystemBackend 外层叠加 WorkspacePathGuard：
    - 强制校验读写/编辑/列目录/检索的路径白名单与只读规则；
    - 越权时返回结构化错误信息字符串/结果（不抛出未捕获崩溃），让 LLM 自主纠偏。
    """
    @staticmethod
    def _strip_win_prefix(p: Path) -> Path:
        s = str(p)
        if s.startswith("\\\\?\\"):
            return Path(s[4:])
        return p

    def __init__(
        self,
        root_dir: str | Path,
        guard: WorkspacePathGuard,
        *,
        virtual_mode: bool = True,
    ) -> None:
        clean_root = self._strip_win_prefix(Path(root_dir).resolve())
        super().__init__(root_dir=str(clean_root), virtual_mode=virtual_mode)
        self._guard = guard

    def _resolve_path(self, key: str) -> Path:
        """兼容 Windows Win32 扩展长度前缀 (\\\\?\\)，防止 deepagents 父类误判 outside root directory"""
        if self.virtual_mode:
            vpath = key if key.startswith("/") else "/" + key
            if ".." in vpath.split("/"):
                raise ValueError(f"Path traversal not allowed: {key}")
            rel = vpath.lstrip("/").replace("\\", "/")
            full = self._strip_win_prefix((self.cwd / rel).resolve())
            try:
                full.relative_to(self._strip_win_prefix(self.cwd))
            except ValueError:
                raise ValueError(f"Path:{full} outside root directory: {self.cwd}") from None
            return full

        return self._strip_win_prefix(super()._resolve_path(key))

    def ls_info(self, path: str) -> list[FileInfo]:
        self._guard.resolve_and_validate(path, operation="list")
        return super().ls_info(path)

    def read(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="read")
        except PermissionError as exc:
            return ReadResult(error=str(exc))
        return super().read(file_path, offset=offset, limit=limit)

    def write(self, file_path: str, content: str) -> WriteResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="write")
        except PermissionError as exc:
            return WriteResult(error=str(exc))
        return super().write(file_path, content)

    def edit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="edit")
        except PermissionError as exc:
            return EditResult(error=str(exc))
        return super().edit(
            file_path,
            old_string=old_string,
            new_string=new_string,
            replace_all=replace_all,
        )

    def grep_raw(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
    ) -> list[GrepMatch] | str:
        try:
            self._guard.resolve_and_validate(path or ".", operation="search")
        except PermissionError as exc:
            return str(exc)
        return super().grep_raw(pattern, path=path, glob=glob)

    def glob_info(self, pattern: str, path: str = "/") -> list[FileInfo]:
        self._guard.resolve_and_validate(path, operation="search")
        return super().glob_info(pattern, path=path)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        responses: list[FileUploadResponse] = []
        for path, data in files:
            try:
                self._guard.resolve_and_validate(path, operation="write")
                responses.extend(super().upload_files([(path, data)]))
            except PermissionError:
                responses.append(FileUploadResponse(path=path, error="permission_denied"))
        return responses

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        responses: list[FileDownloadResponse] = []
        for path in paths:
            try:
                self._guard.resolve_and_validate(path, operation="read")
                responses.extend(super().download_files([path]))
            except PermissionError:
                responses.append(FileDownloadResponse(path=path, error="permission_denied"))
        return responses

class GuardedLocalSandboxBackend(GuardedFilesystemBackend, SandboxBackendProtocol):
    """
    受控本地沙箱后端（实现 DeepAgents SandboxBackendProtocol）：
    - 继承 GuardedFilesystemBackend 全部受控文件操作；
    - 提供 execute / aexecute 解锁 DeepAgents 原生 `execute` 工具；
    - 完整保留 Windows 编码/Bash 兼容、stdin=DEVNULL 防挂起、超时熔断与输出截断。
    """

    def __init__(
        self,
        root_dir: str | Path,
        guard: WorkspacePathGuard,
        *,
        sandbox_id: str = "local_guarded_sandbox",
        timeout_sec: float = _DEFAULT_SHELL_TIMEOUT_SEC,
        max_output_chars: int = _MAX_SHELL_OUTPUT_CHARS,
    ) -> None:
        super().__init__(root_dir=root_dir, guard=guard, virtual_mode=True)
        self._sandbox_id = sandbox_id
        self._timeout_sec = timeout_sec
        self._max_output_chars = max_output_chars
        self._bash_bin = _find_bash_executable()

    @property
    def id(self) -> str:
        return self._sandbox_id

    def execute(self, command: str) -> ExecuteResponse:
        if not command or not command.strip():
            return ExecuteResponse(output="参数错误: command 不能为空", exit_code=1, truncated=False)

        if _is_degenerate_file_write_command(command):
            return ExecuteResponse(
                output=(
                    "[TOOL_POLICY] 检测到试图通过 execute 拼接长脚本写入文件（易触发转义错误与 Token 膨胀）。"
                    "请立即停止该行为，改用原生 write_file 或 edit_file 工具！"
                ),
                exit_code=1,
                truncated=False,
            )

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        try:
            if sys.platform == "win32":
                # 强制切换 UTF-8 代码页 (65001)，彻底解决 Windows cmd/dir 中文路径乱码导致的模型重试
                win_cmd = f"chcp 65001 >nul & {command}"
                completed = subprocess.run(
                    win_cmd,
                    shell=True,
                    cwd=str(self._guard.primary_root),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    timeout=self._timeout_sec,
                )
            else:
                completed = subprocess.run(
                    [self._bash_bin, "-c", command],
                    shell=False,
                    cwd=str(self._guard.primary_root),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    timeout=self._timeout_sec,
                )
        except subprocess.TimeoutExpired:
            return ExecuteResponse(
                output=f"命令执行超时（已超过 {self._timeout_sec:.0f}s 并强制终止）",
                exit_code=124,
                truncated=False,
            )
        except Exception as exc:
            logger.exception("[GuardedLocalSandboxBackend] Shell 执行异常: %r", exc)
            return ExecuteResponse(
                output=f"命令执行异常 ({type(exc).__name__}): {exc}",
                exit_code=1,
                truncated=False,
            )

        parts: list[str] = []
        if completed.stdout and completed.stdout.strip():
            parts.append(completed.stdout.rstrip())
        if completed.stderr and completed.stderr.strip():
            parts.append(f"[STDERR]\n{completed.stderr.rstrip()}")

        combined = "\n".join(parts) if parts else "(命令执行完成，无标准输出)"
        truncated = False
        if len(combined) > self._max_output_chars:
            combined = combined[: self._max_output_chars] + "\n... [输出已截断]"
            truncated = True

        return ExecuteResponse(
            output=combined,
            exit_code=completed.returncode,
            truncated=truncated,
        )

    async def aexecute(self, command: str) -> ExecuteResponse:
        return await asyncio.to_thread(self.execute, command)


class BackendFactory:
    """
    DeepAgents 存储与执行后端工厂（替代原 BuiltInToolProvider）：
    - ephemeral: 纯内存 StateBackend，零宿主机副作用
    - wiki_restricted: 专为知识库三阶段目录设计的受控后端（debug 可写，gold/release 强制只读）
    - local_sandbox: 受控本地沙箱后端，解锁原生文件系统工具 + execute Shell 工具
    """

    @staticmethod
    def create(
        profile: BackendProfile = "ephemeral",
        *,
        workspace_root: Optional[str | Path] = None,
        allowed_roots: Optional[Sequence[str | Path]] = None,
        extra_rules: Sequence[PathAccessRule] = (),
        enable_shell: bool = False,
        shell_timeout_sec: float = _DEFAULT_SHELL_TIMEOUT_SEC,
    ) -> BackendProtocol:
        if profile == "ephemeral":
            return StateBackend()


        primary = Path(workspace_root).resolve() if workspace_root else Path.cwd().resolve()
        roots: list[str | Path] = [primary]
        if allowed_roots:
            for r in allowed_roots:
                resolved = Path(r).resolve()
                if resolved not in roots:
                    roots.append(resolved)

        if profile == "wiki_restricted":
            rules = (*WIKI_THREE_STAGE_RULES, *extra_rules)
            guard = WorkspacePathGuard(roots, rules=rules)
            return GuardedFilesystemBackend(root_dir=primary, guard=guard, virtual_mode=True)

        if profile == "local_sandbox":
            guard = WorkspacePathGuard(roots, rules=extra_rules)
            if enable_shell:
                return GuardedLocalSandboxBackend(
                    root_dir=primary,
                    guard=guard,
                    timeout_sec=shell_timeout_sec,
                )
            return GuardedFilesystemBackend(root_dir=primary, guard=guard, virtual_mode=True)

        raise ValueError(f"Unsupported backend profile: '{profile}'")
