# infra/tools/git_tools.py
import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)

# ==================== 全局可配置默认常量 ====================
_LOCAL_GIT_TIMEOUT_SEC: float = 30.0
_REMOTE_GIT_TIMEOUT_SEC: float = 120.0
_DEFAULT_LOG_LIMIT: int = 20
_MAX_LOG_LIMIT: int = 100
_DEFAULT_SHOW_MAX_CHARS: int = 4_000
_MAX_SHOW_CHARS_LIMIT: int = 20_000
_MAX_DIFF_OUTPUT_CHARS: int = 12_000
_DEFAULT_REMOTE_NAME: str = "origin"
_REQUIRE_APPROVAL_FOR_PUSH: bool = True

_GIT_ENV_KEYS: tuple[str, ...] = ("GIT_EXECUTABLE", "GIT_BIN")
_GIT_NON_INTERACTIVE_ENV: dict[str, str] = {
    "GIT_TERMINAL_PROMPT": "0",
    "GCM_INTERACTIVE": "never",
    "GIT_ASKPASS": "",
    "SSH_ASKPASS": "",
}
_UNIX_EXTRA_BIN_DIRS: tuple[str, ...] = (
    "/usr/bin",
    "/usr/local/bin",
    "/opt/homebrew/bin",
    "/opt/local/bin",
)
# ==========================================================


def _find_git_executable() -> str:
    """全平台动态定位 git 可执行文件（兼容 Windows / Linux / macOS 及非登录 Shell 环境）"""
    for env_key in _GIT_ENV_KEYS:
        env_git = os.environ.get(env_key, "").strip()
        if env_git and Path(env_git).is_file():
            return str(Path(env_git).resolve())

    git_cmd = shutil.which("git")
    if git_cmd:
        return git_cmd

    extra_dirs: List[Path] = []

    if sys.platform == "win32":
        try:
            import winreg

            reg_views = (
                winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
                winreg.KEY_READ | winreg.KEY_WOW64_32KEY,
            )
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for access in reg_views:
                    try:
                        with winreg.OpenKey(hive, r"SOFTWARE\GitForWindows", 0, access) as key:
                            install_path, _ = winreg.QueryValueEx(key, "InstallPath")
                            if install_path:
                                base = Path(install_path)
                                extra_dirs.extend([base / "bin", base / "cmd"])
                    except OSError:
                        continue
        except ImportError:
            pass

        for env_var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            root = os.environ.get(env_var)
            if not root:
                continue
            base = Path(root) / ("Programs/Git" if env_var == "LocalAppData" else "Git")
            extra_dirs.extend([base / "bin", base / "cmd"])
    else:
        home = Path.home()
        extra_dirs.extend([Path(p) for p in _UNIX_EXTRA_BIN_DIRS])
        extra_dirs.extend([home / ".local" / "bin", home / "bin"])

    valid_extra = [str(d) for d in extra_dirs if d.is_dir()]
    if valid_extra:
        current_path = os.environ.get("PATH", "")
        merged_path = os.pathsep.join([*valid_extra, current_path] if current_path else valid_extra)
        git_cmd = shutil.which("git", path=merged_path)
        if git_cmd:
            return git_cmd

    logger.warning("未能在系统 PATH 或标准安装路径中找到 git 可执行文件，将回退使用默认 'git' 命令。")
    return "git"


class _GitLogInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    limit: int = Field(
        default=_DEFAULT_LOG_LIMIT,
        ge=1,
        le=_MAX_LOG_LIMIT,
        description="获取的最近提交数量",
    )
    since: Optional[str] = Field(default=None, description="起始时间过滤，如 '2026-01-01' 或 '30 days ago'")
    until: Optional[str] = Field(default=None, description="截止时间过滤，如 '2026-10-31'")
    path_filter: Optional[str] = Field(default=None, description="限定子目录或文件路径过滤")


class _GitShowBatchInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    commits: List[str] = Field(description="要批量查看的 Commit Hash 列表（支持一次传入 10~30 个）")
    output_dir: Optional[str] = Field(
        default=None,
        description="可选：若提供目标目录路径，则自动将每个 Commit 的详情以 `<hash>.md` 写入该目录并返回汇总",
    )
    max_chars_per_commit: int = Field(
        default=_DEFAULT_SHOW_MAX_CHARS,
        ge=500,
        le=_MAX_SHOW_CHARS_LIMIT,
        description="返回文本中单个 Commit 的最大字符数（写入文件时保留完整内容）",
    )


class _GitStatusDiffInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    staged: bool = Field(default=False, description="是否查看已暂存区（--cached）的变更差异")


class _GitBranchInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    include_remote: bool = Field(default=True, description="是否包含远程分支列表（对应 -a）")
    fetch_first: bool = Field(default=False, description="查询前是否先执行 git fetch 同步远程分支")


class _GitCheckoutInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    branch: str = Field(description="目标分支名称（如 'master' 或 'debug_l60130933'）")
    create: bool = Field(default=False, description="是否基于当前 HEAD 新建并切换分支（对应 -b）")
    fetch_first: bool = Field(default=True, description="切换前是否先执行 git fetch 更新远程引用（新建分支时自动忽略）")


class _GitCloneInput(BaseModel):
    repo_url: str = Field(description="远程仓库地址（HTTPS 或 SSH）")
    target_dir: str = Field(description="克隆落盘的目标目录路径（须位于允许的工作区白名单内）; 目标目录及父目录会自动创建，无需提前执行 mkdir")
    branch: Optional[str] = Field(
        default=None,
        description="指定克隆的目标分支名称。若已知需要切换到特定分支，请务必在此直接传入，避免克隆后再二次切换",
    )
    depth: Optional[int] = Field(default=None, ge=1, description="浅克隆深度（如 1 表示仅拉取最新提交）")


class _GitPullInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    remote: str = Field(default=_DEFAULT_REMOTE_NAME, description="远程仓库名称，默认 origin")
    branch: Optional[str] = Field(default=None, description="指定拉取的远程分支名称")


class _GitAddCommitInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    message: str = Field(description="提交说明（Commit Message）")
    paths: Optional[List[str]] = Field(
        default=None,
        description="要暂存的文件/目录路径列表（留空则默认暂存全部变更 '.'）",
    )


class _GitPushInput(BaseModel):
    repo_path: str = Field(description="Git 仓库根目录路径")
    remote: str = Field(default=_DEFAULT_REMOTE_NAME, description="远程仓库名称，默认 origin")
    branch: Optional[str] = Field(default=None, description="指定推送的目标分支名称")

@ToolProviderCatalog.register_provider(
    provider_id="git_tools",
    priority=20,
)
class GitToolProvider:
    """受控全功能 Git 工具集（支持历史查询、批量 Diff 导出、状态对比、分支管理、克隆、拉取、提交与受控推送）"""

    def __init__(
        self,
        allowed_roots: Optional[Sequence[str | Path]] = None,
        allowed_agents: Optional[Sequence[str]] = None,
        require_approval_for_push: bool = _REQUIRE_APPROVAL_FOR_PUSH,
    ) -> None:
        raw_roots = allowed_roots or [Path.cwd()]
        self._roots: List[Path] = [Path(r).resolve() for r in raw_roots if str(r).strip()]
        if not self._roots:
            self._roots = [Path.cwd().resolve()]
        self._allowed_agents = set(allowed_agents) if allowed_agents is not None else None
        self._require_approval_for_push = require_approval_for_push
        self._git_bin = _find_git_executable()

    def _resolve_safe_path(self, raw_path: str) -> Path:
        clean = raw_path.strip()
        # 兼容沙箱虚拟根路径格式（如 "/temp_repos/buildframe" -> "<workspace_root>/temp_repos/buildframe"）
        if sys.platform == "win32" and clean.startswith(("/", "\\")) and not clean.startswith("//"):
            candidate = self._roots[0] / clean.lstrip("/\\")
        else:
            candidate = Path(clean)
            if not candidate.is_absolute():
                candidate = self._roots[0] / candidate

        resolved = candidate.resolve()
        for root in self._roots:
            try:
                resolved.relative_to(root)
                return resolved
            except ValueError:
                continue
        raise PermissionError(f"[SECURITY] 拒绝越权路径访问: '{raw_path}'")

    def _run_git(
        self,
        work_dir: Path,
        args: List[str],
        timeout: float = _LOCAL_GIT_TIMEOUT_SEC,
    ) -> str:
        env = os.environ.copy()
        git_parent = Path(self._git_bin).parent
        if str(git_parent) != "." and str(git_parent) not in env.get("PATH", ""):
            env["PATH"] = f"{git_parent}{os.pathsep}{env.get('PATH', '')}"

        # 注入非交互环境变量，防止无免密凭据时卡死在密码/SSH确认提示
        env.update(_GIT_NON_INTERACTIVE_ENV)

        try:
            completed = subprocess.run(
                [self._git_bin, "-c", "core.quotepath=false", *args],
                cwd=str(work_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"Git 命令执行超时（>{timeout}s），已强制终止以防进程挂起（请检查网络连通性或免密凭据配置）。"
            ) from exc

        if completed.returncode != 0:
            err_msg = (
                completed.stderr.strip()
                or completed.stdout.strip()
                or f"git exited with {completed.returncode}"
            )
            raise RuntimeError(err_msg)
        return completed.stdout

    async def _git_log(
        self,
        repo_path: str,
        limit: int = _DEFAULT_LOG_LIMIT,
        since: Optional[str] = None,
        until: Optional[str] = None,
        path_filter: Optional[str] = None,
    ) -> str:
        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            cmd = ["log", f"-n{limit}", "--pretty=format:%H | %ad | %an | %s", "--date=short"]
            if since:
                cmd.append(f"--since={since}")
            if until:
                cmd.append(f"--until={until}")
            if path_filter:
                cmd.extend(["--", path_filter])
            try:
                return self._run_git(repo_dir, cmd) or "未查询到符合条件的提交记录。"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    async def _git_show_batch(
        self,
        repo_path: str,
        commits: List[str],
        output_dir: Optional[str] = None,
        max_chars_per_commit: int = _DEFAULT_SHOW_MAX_CHARS,
    ) -> str:
        if not commits:
            return "参数错误: commits 列表不能为空"

        try:
            repo_dir = self._resolve_safe_path(repo_path)
            out_path = self._resolve_safe_path(output_dir) if output_dir else None
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            if out_path is not None:
                out_path.mkdir(parents=True, exist_ok=True)

            summaries: List[str] = []
            for commit_hash in commits:
                clean_hash = commit_hash.strip()
                if not clean_hash:
                    continue
                try:
                    detail = self._run_git(repo_dir, ["show", "--stat", "--patch", clean_hash])
                    if out_path is not None:
                        target_file = out_path / f"{clean_hash}.md"
                        target_file.write_text(detail, encoding="utf-8")
                        summaries.append(f"✅ {clean_hash} -> 已写入 {target_file.name} ({len(detail)} 字符)")
                    else:
                        snippet = (
                            detail[:max_chars_per_commit] + "\n... [已截断]"
                            if len(detail) > max_chars_per_commit
                            else detail
                        )
                        summaries.append(f"=== Commit {clean_hash} ===\n{snippet}")
                except Exception as exc:
                    summaries.append(f"❌ {clean_hash} 获取失败: {exc}")

            return "\n\n".join(summaries)

        return await asyncio.to_thread(_exec)

    async def _git_status_diff(self, repo_path: str, staged: bool = False) -> str:
        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            try:
                status = self._run_git(repo_dir, ["status", "--short", "--branch"])
                diff_args = ["diff", "--cached"] if staged else ["diff"]
                diff = self._run_git(repo_dir, diff_args)
                if len(diff) > _MAX_DIFF_OUTPUT_CHARS:
                    diff = diff[:_MAX_DIFF_OUTPUT_CHARS] + f"\n... [差异内容超过 {_MAX_DIFF_OUTPUT_CHARS} 字符已截断]"
                return f"=== Status ===\n{status.strip() or '(工作区干净)'}\n\n=== Diff ===\n{diff or '(无内容差异)'}"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    async def _git_branch(
        self,
        repo_path: str,
        include_remote: bool = True,
        fetch_first: bool = False,
    ) -> str:
        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            try:
                if fetch_first:
                    self._run_git(repo_dir, ["fetch", "--prune"], timeout=_REMOTE_GIT_TIMEOUT_SEC)
                cmd = ["branch", "-a"] if include_remote else ["branch"]
                out = self._run_git(repo_dir, cmd)
                return out.strip() or "(未检测到任何分支)"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    async def _git_checkout(
        self,
        repo_path: str,
        branch: str,
        create: bool = False,
        fetch_first: bool = True,
    ) -> str:
        clean_branch = branch.strip()
        if not clean_branch:
            return "参数错误: branch 不能为空"
        if clean_branch.startswith("origin/"):
            clean_branch = clean_branch[len("origin/"):]

        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            try:
                if create:
                    self._run_git(repo_dir, ["checkout", "-b", clean_branch])
                else:
                    if fetch_first:
                        self._run_git(repo_dir, ["fetch", _DEFAULT_REMOTE_NAME], timeout=_REMOTE_GIT_TIMEOUT_SEC)
                    self._run_git(repo_dir, ["checkout", clean_branch])

                current = self._run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
                latest_commit = self._run_git(repo_dir, ["log", "-1", "--oneline"]).strip()
                return f"✅ 已切换至分支: {current}\n当前最新提交: {latest_commit}"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)
    async def _git_clone(
        self,
        repo_url: str,
        target_dir: str,
        branch: Optional[str] = None,
        depth: Optional[int] = None,
    ) -> str:
        if not repo_url.strip():
            return "参数错误: repo_url 不能为空"
        try:
            dest = self._resolve_safe_path(target_dir)
        except PermissionError as exc:
            return str(exc)

        if dest.exists() and any(dest.iterdir()):
            return f"克隆取消: 目标目录 '{dest}' 已存在且非空。"

        def _exec() -> str:
            dest.parent.mkdir(parents=True, exist_ok=True)
            cmd = ["clone", repo_url.strip(), str(dest)]
            if branch:
                cmd.extend(["--branch", branch.strip()])
            if depth is not None:
                cmd.extend(["--depth", str(depth)])
            try:
                out = self._run_git(dest.parent, cmd, timeout=_REMOTE_GIT_TIMEOUT_SEC)
                return f"✅ 克隆成功: {dest}\n{out}".strip()
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    async def _git_pull(
        self,
        repo_path: str,
        remote: str = _DEFAULT_REMOTE_NAME,
        branch: Optional[str] = None,
    ) -> str:
        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            cmd = ["pull", remote.strip()]
            if branch:
                cmd.append(branch.strip())
            try:
                out = self._run_git(repo_dir, cmd, timeout=_REMOTE_GIT_TIMEOUT_SEC)
                return out.strip() or "✅ 已是最新状态。"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    async def _git_add_commit(
        self,
        repo_path: str,
        message: str,
        paths: Optional[List[str]] = None,
    ) -> str:
        if not message.strip():
            return "参数错误: message 不能为空"
        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            try:
                target_paths = paths if paths else ["."]
                self._run_git(repo_dir, ["add", "--", *target_paths])
                out = self._run_git(repo_dir, ["commit", "-m", message.strip()])
                return out.strip() or "✅ 本地提交成功。"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    async def _git_push(
        self,
        repo_path: str,
        remote: str = _DEFAULT_REMOTE_NAME,
        branch: Optional[str] = None,
    ) -> str:
        try:
            repo_dir = self._resolve_safe_path(repo_path)
        except PermissionError as exc:
            return str(exc)

        def _exec() -> str:
            cmd = ["push", remote.strip()]
            if branch:
                cmd.append(branch.strip())
            try:
                out = self._run_git(repo_dir, cmd, timeout=_REMOTE_GIT_TIMEOUT_SEC)
                return out.strip() or "✅ 推送成功。"
            except Exception as exc:
                return f"[GIT_ERROR] {exc}"

        return await asyncio.to_thread(_exec)

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                coroutine=self._git_log,
                name="git__log",
                description="查询指定 Git 仓库的提交历史列表（支持 since/until 时间区间与路径过滤，内置全平台 Git 环境）。",
                args_schema=_GitLogInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_show_batch,
                name="git__show_batch",
                description="批量获取多个 Commit 的变更详情（Diff），并支持直接批量导出为 `<hash>.md` 文件。",
                args_schema=_GitShowBatchInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_status_diff,
                name="git__status_diff",
                description="查看 Git 仓库当前工作区或暂存区的文件状态（status）及具体代码差异（diff）。",
                args_schema=_GitStatusDiffInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_branch,
                name="git__branch",
                description="查看 Git 仓库的本地及远程分支列表（支持可选先执行 fetch 同步远程分支）。",
                args_schema=_GitBranchInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_checkout,
                name="git__checkout",
                description="切换 Git 仓库分支（自动支持远程分支检出、创建新分支并返回最新提交信息，内置全平台 Git 环境）。",
                args_schema=_GitCheckoutInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_clone,
                name="git__clone",
                description="将远程 Git 仓库克隆到工作区白名单内的指定目录（支持直接指定分支与浅克隆 depth）。",
                args_schema=_GitCloneInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_pull,
                name="git__pull",
                description="从远程仓库拉取最新代码并合并到当前分支。",
                args_schema=_GitPullInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_add_commit,
                name="git__add_commit",
                description="一步完成暂存变更（git add）与本地提交（git commit），减少多轮交互耗时。",
                args_schema=_GitAddCommitInput,
            ),
            StructuredTool.from_function(
                coroutine=self._git_push,
                name="git__push",
                description="将本地提交推送至远程仓库（受控高危操作，默认需要人工审批确认）。",
                args_schema=_GitPushInput,
                metadata={"requires_approval": self._require_approval_for_push},
            ),
        ]
