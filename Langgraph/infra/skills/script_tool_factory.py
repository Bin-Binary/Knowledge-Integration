# infra/skills/script_tool_factory.py
import shutil
import asyncio
import logging
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from schemas.integration import SkillMetadata

logger = logging.getLogger(__name__)

_WRITE_OPERATION_EXTENSIONS = {".py", ".mjs", ".js", ".sh"}

_OKL_WRITE_SUBCOMMANDS = {"scaffold", "done", "write", "patch"}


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
    ) -> None:
        self._node_executable = node_executable
        self._knowledge_vault_root = knowledge_vault_root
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
        for script_path in sorted(scripts_dir.iterdir()):
            if not script_path.is_file():
                continue
            if not self._is_executable_script(script_path):
                continue

            tool = self._create_tool(script_path, skill.name)
            if tool is not None:
                tools.append(tool)

        return tools

    def _is_executable_script(self, path: Path) -> bool:
        """判断文件是否为受控可执行脚本类型"""
        return path.suffix.lower() in _WRITE_OPERATION_EXTENSIONS

    def _detect_requires_approval(
        self, script_path: Path, script_name: str, args: Optional[List[str]] = None
    ) -> bool:
        """启发式判断脚本是否涉及写入/修改操作

        三层检测：
        1. 文件名关键词匹配（write/create/update/modify/...）；
        2. 动态写入子命令识别：多子命令 CLI（如 okl.mjs）参数中含写入子命令（scaffold/done/write/patch）时同样触发；
        3. 通用写入标志参数检测（--write/--force 等）。
        """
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
                if arg_lower in _OKL_WRITE_SUBCOMMANDS:
                    return True
                if arg_lower in ("--write", "--force", "--overwrite"):
                    return True

        return False

    def _resolve_executable(self, script_path: Path) -> str:
        """根据脚本扩展名选择解释器"""
        suffix = script_path.suffix.lower()
        if suffix == ".py":
            return sys.executable
        if suffix in (".mjs", ".js"):
            return self._node_executable
        if suffix == ".sh":
            return "bash"
        return sys.executable

    def _maybe_inject_kb_root(
        self, script_path: Path, args: List[str]
    ) -> List[str]:
        """当 knowledge_vault_root 存在且脚本为 okl 类脚手架时，自动追加 --kb-root"""
        if not self._knowledge_vault_root:
            return args

        script_name = script_path.stem.lower()
        is_okl_script = "okl" in script_name or script_path.suffix.lower() in (".mjs", ".js")
        has_kb_root_flag = any(a == "--kb-root" for a in args)
        uses_resolve_or_scaffold = any(
            a.lower() in ("resolve", "scaffold", "pipeline", "lint", "report")
            for a in args
        )

        if is_okl_script and not has_kb_root_flag and uses_resolve_or_scaffold:
            kb_path = str(Path(self._knowledge_vault_root) / "release" / "code-kb")
            return [*args, "--kb-root", kb_path]

        return args

    def _create_tool(self, script_path: Path, skill_name: str) -> Optional[StructuredTool]:
        """将单个脚本封装为受控 StructuredTool（异步非阻塞版本）"""
        script_name = script_path.stem
        abs_script = str(script_path.resolve())
        factory_self = self

        async def _run_script_async(args: List[str]) -> str:
            for a in args:
                if _is_path_traversal(a):
                    return "[SECURITY] 拒绝执行：参数包含路径穿越模式 ('..')"

            injected_args = factory_self._maybe_inject_kb_root(script_path, args)
            executable = factory_self._resolve_executable(script_path)
            full_cmd = [executable, abs_script, *injected_args]

            try:
                result = await asyncio.to_thread(
                    subprocess.run,
                    full_cmd,
                    shell=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",                    
                    timeout=300,
                )
                if result.returncode != 0:
                    logger.error(
                        "[ScriptToolFactory] 脚本 '%s' 执行失败 (rc=%d): %s",
                        script_name,
                        result.returncode,
                        result.stderr[:500],
                    )
                    return f"脚本执行失败 (返回码 {result.returncode}): {result.stderr[:200]}"
                return result.stdout
            except subprocess.TimeoutExpired:
                return f"脚本 '{script_name}' 执行超时（300s）"
            except FileNotFoundError as exc:
                return f"脚本执行失败：找不到解释器 '{executable}' — {exc}"
            except Exception as exc:
                return f"脚本执行异常: {exc}"

        requires_approval = self._detect_requires_approval(script_path, script_name)
        tool_name = f"{skill_name}__{script_name}"
        tool_description = (
            f"执行技能 '{skill_name}' 的受控脚本 '{script_name}'。"
            f"{' ⚠️ 该操作涉及文件写入/修改，需人工审批。' if requires_approval else ''}"
        )

        return StructuredTool.from_function(
            coroutine=_run_script_async,
            name=tool_name,
            description=tool_description,
            args_schema=_ScriptInputSchema,
            metadata={"requires_approval": requires_approval, "skill_name": skill_name},
        )
