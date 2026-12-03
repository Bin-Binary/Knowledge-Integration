# infra/skills/script_tool_factory.py
import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field

from langchain_core.tools import StructuredTool
from langgraph.types import interrupt

from schemas.integration import SkillMetadata

logger = logging.getLogger(__name__)

# ==================== 可配置常量 ====================
_SUPPORTED_SCRIPT_EXTENSIONS: tuple[str, ...] = (
    ".py",
    ".mjs",
    ".js",
    ".mts",
    ".ts",
    ".sh",
    ".shell",
    ".ps1",
    ".bat",
    ".cmd",
)
_OKL_WRITE_SUBCOMMANDS: set[str] = {"scaffold", "done", "write", "patch"}
_SCRIPT_TIMEOUT_SEC: float = 300.0
_MAX_ERROR_LOG_CHARS: int = 500
# ====================================================


def _is_path_traversal(arg: str) -> bool:
    """检测参数中是否包含路径穿越模式（..）"""
    return ".." in Path(arg).parts or ".." in arg.replace("\\", "/").split("/")


class _ScriptInputSchema(BaseModel):
    """受控脚本的通用强类型输入"""

    args: List[str] = Field(
        default_factory=list,
        description="传递给脚本的合法参数列表",
    )


class ScriptToolFactory:
    """
    受控脚本工具工厂：将授权技能目录下 scripts/ 中的可执行脚本封装为安全的 LangChain StructuredTool。

    安全红线：
    1. 禁止暴露通用任意命令 bash 工具；
    2. 强制拦截路径穿越（..）；
    3. 涉及写入/修改文件操作的脚本调用，标记 metadata.requires_approval=True。
    """

    def __init__(
        self,
        node_executable: str = "node",
        knowledge_vault_root: Optional[str] = None,
        requires_approval: bool = False,
    ) -> None:
        self._node_executable = node_executable
        self._knowledge_vault_root = knowledge_vault_root
        self.requires_approval= requires_approval
        if shutil.which(node_executable) is None:
            logger.warning(
                "[ScriptToolFactory] Node.js 解释器 '%s' 在系统 PATH 中未找到，.mjs/.js 脚本可能无法执行",
                node_executable,
            )

    def create_tools_for_skill(
        self,
        skill: SkillMetadata,
    ) -> List[StructuredTool]:
        """为单个技能的 scripts/ 目录生成受控 StructuredTool 列表"""
        if not skill.has_scripts:
            return []

        scripts_dir = skill.skill_dir / "scripts"
        if not scripts_dir.is_dir():
            return []

        tools: List[StructuredTool] = []
        seen_names: set[str] = set()
        for script_path in sorted(scripts_dir.iterdir()):
            if not script_path.is_file() or not self._is_executable_script(script_path):
                continue

            tool = self._create_tool(script_path, skill.name, seen_names)
            if tool is not None:
                tools.append(tool)

        return tools

    def _is_executable_script(self, path: Path) -> bool:
        """判断文件是否为受控可执行脚本类型"""
        return path.suffix.lower() in _SUPPORTED_SCRIPT_EXTENSIONS

    def _detect_requires_approval(
        self, script_path: Path, script_name: str, args: Optional[List[str]] = None
    ) -> bool:
        """启发式判断脚本是否涉及写入/修改操作"""
        name_lower = script_name.lower()
        write_keywords = (
            "write", "create", "update", "modify", "delete", "remove",
            "generate", "export", "save", "patch", "apply",
        )
        if any(kw in name_lower for kw in write_keywords):
            return True

        if args:
            for arg in args:
                arg_lower = arg.lower()
                if arg_lower in _OKL_WRITE_SUBCOMMANDS or arg_lower in ("--write", "--force", "--overwrite"):
                    return True

        return False
    def _find_bash_executable(self) -> str:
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

    def _resolve_command_prefix(self, script_path: Path) -> List[str]:
        """根据脚本扩展名与当前操作系统返回执行命令前缀"""
        suffix = script_path.suffix.lower()
        if suffix == ".py":
            return [sys.executable]
        if suffix in (".mjs", ".js"):
            return [self._node_executable]
        if suffix in (".mts", ".ts"):
            tsx_cmd = shutil.which("tsx") or shutil.which("tsx.cmd")
            if tsx_cmd:
                return [tsx_cmd]
            npx_cmd = shutil.which("npx") or shutil.which("npx.cmd")
            if npx_cmd:
                return [npx_cmd, "tsx"]
            return [self._node_executable]
        if suffix in (".sh", ".shell"):
            return [self._find_bash_executable()]
        if suffix == ".ps1":
            pwsh = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
            return [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        if suffix in (".bat", ".cmd"):
            return ["cmd.exe", "/c"]
        return [sys.executable]

    def _maybe_inject_kb_root(
        self, script_path: Path, args: List[str]
    ) -> List[str]:
        """当 knowledge_vault_root 存在且脚本为 okl 类脚手架时，自动追加 --kb-root"""
        if not self._knowledge_vault_root:
            return args

        script_name = script_path.stem.lower()
        is_okl_script = "okl" in script_name or script_path.suffix.lower() in (".mjs", ".js", ".mts", ".ts")
        has_kb_root_flag = any(a == "--kb-root" for a in args)
        uses_resolve_or_scaffold = any(
            a.lower() in ("resolve", "scaffold", "pipeline", "lint", "report")
            for a in args
        )

        if is_okl_script and not has_kb_root_flag and uses_resolve_or_scaffold:
            kb_path = str(Path(self._knowledge_vault_root) / "release" / "code-kb")
            return [*args, "--kb-root", kb_path]

        return args

    def _create_tool(
        self,
        script_path: Path,
        skill_name: str,
        seen_names: set[str],
    ) -> Optional[StructuredTool]:
        """将单个脚本封装为受控 StructuredTool（异步非阻塞、全平台多语言版本）"""
        script_name = script_path.stem
        abs_script = str(script_path.resolve())
        script_dir = str(script_path.parent.resolve())
        factory_self = self

        # 若同目录下存在同名不同后缀脚本（如 foo.py 与 foo.sh），自动拼接后缀去重
        base_tool_name = f"{skill_name}__{script_name}"
        if base_tool_name in seen_names:
            ext_tag = script_path.suffix.lstrip(".").lower()
            tool_name = f"{base_tool_name}_{ext_tag}"
        else:
            tool_name = base_tool_name
        seen_names.add(tool_name)

        is_write_script = self._detect_requires_approval(script_path, script_name)
        static_requires_approval = is_write_script and self.requires_approval
        tool_description = (
            f"执行技能 '{skill_name}' 的受控脚本 '{script_path.name}'。"
            f"{' ⚠️ 该操作涉及文件写入/修改，需人工审批。' if static_requires_approval else ''}"
        )

        async def _run_script_async(args: List[str]) -> str:
            for a in args:
                if _is_path_traversal(a):
                    return "[SECURITY] 拒绝执行：参数包含路径穿越模式 ('..')"

            # 仅当开启审批总开关、且静态检查未命中（未在基类触发过审批）时，才对动态写入子命令触发审批
            if (
                factory_self.requires_approval
                and not static_requires_approval
                and factory_self._detect_requires_approval(script_path, script_name, args=args)
            ):
                decision = interrupt(
                    {
                        "type": "tool_approval",
                        "tool_name": tool_name,
                        "tool_args": {"args": args},
                        "reason": f"脚本 '{script_path.name}' 携带高危写入参数 {args}，需要人工确认后方可执行。",
                    }
                )
                if isinstance(decision, dict) and not decision.get("approved", False):
                    return f"[SECURITY] 人工审批拒绝执行脚本 '{script_path.name}'。"

            injected_args = factory_self._maybe_inject_kb_root(script_path, args)
            cmd_prefix = factory_self._resolve_command_prefix(script_path)
            full_cmd = [*cmd_prefix, abs_script, *injected_args]

            try:
                result = await asyncio.to_thread(
                    subprocess.run,
                    full_cmd,
                    cwd=script_dir,
                    stdin=subprocess.DEVNULL,
                    shell=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=_SCRIPT_TIMEOUT_SEC,
                )
                if result.returncode != 0:
                    err_detail = (result.stderr or result.stdout or "").strip()
                    logger.error(
                        "[ScriptToolFactory] 脚本 '%s' 执行失败 (rc=%d): %s",
                        script_path.name,
                        result.returncode,
                        err_detail[:_MAX_ERROR_LOG_CHARS],
                    )
                    return f"脚本执行失败 (返回码 {result.returncode}): {err_detail[:_MAX_ERROR_LOG_CHARS]}"
                return result.stdout
            except subprocess.TimeoutExpired:
                return f"脚本 '{script_name}' 执行超时（{_SCRIPT_TIMEOUT_SEC}s）"
            except FileNotFoundError as exc:
                return f"脚本执行失败：找不到解释器 '{cmd_prefix[0]}' — {exc}"
            except Exception as exc:
                return f"脚本执行异常: {exc}"

        return StructuredTool.from_function(
            coroutine=_run_script_async,
            name=tool_name,
            description=tool_description,
            args_schema=_ScriptInputSchema,
            metadata={"requires_approval": static_requires_approval, "skill_name": skill_name},
        )
