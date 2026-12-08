# infra/backends/sandbox.py
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from deepagents.backends.protocol import ExecuteResponse, SandboxBackendProtocol

from infra.backends.filesystem import GuardedFilesystemBackend
from infra.backends.permissions import WorkspacePathGuard

logger = logging.getLogger(__name__)

MAX_SHELL_OUTPUT_CHARS = 24_000
DEFAULT_SHELL_TIMEOUT_SEC = 60.0


def find_bash_executable() -> str:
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


def is_degenerate_file_write_command(command: str) -> bool:
    """反退化护栏：拦截大模型试图通过 Shell 拼接超长内联脚本写文件的行为"""
    if len(command) <= 600:
        return False
    cmd_lower = command.lower()
    return (
        ("python" in cmd_lower and "-c" in cmd_lower and ("open(" in cmd_lower or "write_text(" in cmd_lower))
        or "set-content" in cmd_lower
        or "out-file" in cmd_lower
    )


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
        timeout_sec: float = DEFAULT_SHELL_TIMEOUT_SEC,
        max_output_chars: int = MAX_SHELL_OUTPUT_CHARS,
    ) -> None:
        super().__init__(root_dir=root_dir, guard=guard, virtual_mode=True)
        self._sandbox_id = sandbox_id
        self._timeout_sec = timeout_sec
        self._max_output_chars = max_output_chars
        self._bash_bin = find_bash_executable()

    @property
    def id(self) -> str:
        return self._sandbox_id

    def execute(self, command: str) -> ExecuteResponse:
        if not command or not command.strip():
            return ExecuteResponse(output="参数错误: command 不能为空", exit_code=1, truncated=False)

        if is_degenerate_file_write_command(command):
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
