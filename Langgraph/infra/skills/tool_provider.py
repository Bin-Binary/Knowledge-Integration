# infra/skills/tool_provider.py
import asyncio
import logging
from pathlib import Path
from typing import Dict, List, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.skills.script_tool_factory import ScriptToolFactory
from infra.tools.registry import ToolProviderCatalog
from protocols.integration import SkillCatalogProtocol

logger = logging.getLogger(__name__)


class _ReadSkillDocInput(BaseModel):
    skill_name: str = Field(
        description="要查阅的技能名称（例如 'using-okl'、'okl-authoring'、'okl-deep-analysis'）"
    )
    relative_path: str = Field(
        default="SKILL.md",
        description="技能目录内的相对文件路径（默认 'SKILL.md'，也可查阅如 'pipelines/ingest/overview.md' 或 'references/...'）",
    )


@ToolProviderCatalog.register_provider(provider_id="skill_scripts", priority=20)
class SkillScriptToolProvider:
    """
    受控 Skill 工具提供者（对齐主流 Coding Agent 多 Skill 协同能力）：
    1. 为包含 scripts/ 的授权技能生成受控执行工具（<skill_name>__<script_name>）；
    2. 暴露通用只读自省工具 `skill__read_doc`，允许执行器在运行期按需查阅关联技能的手册、流水线定义与参考模板。
    """

    def __init__(
        self,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        node_executable: str = "node",
        knowledge_vault_root: Optional[str] = None,
    ) -> None:
        self._skill_catalog = skill_catalog
        self._factory: Optional[ScriptToolFactory] = (
            ScriptToolFactory(
                node_executable=node_executable,
                knowledge_vault_root=knowledge_vault_root,
            )
            if skill_catalog is not None
            else None
        )
        self._agent_tool_cache: Dict[str, List[BaseTool]] = {}

    def _build_read_doc_tool(self, agent_name: str) -> BaseTool:
        """构建按 agent_name 隔离的关联技能文档读取工具"""
        catalog = self._skill_catalog

        async def _read_skill_doc(skill_name: str, relative_path: str = "SKILL.md") -> str:
            if catalog is None:
                return "外部技能目录未启用。"

            allowed_map = {
                m.name: m for m in catalog.list_skills_for_agent(agent_name)
            }
            if skill_name not in allowed_map:
                available = ", ".join(sorted(allowed_map.keys())) or "无"
                return f"[SECURITY] 无权访问或未找到技能 '{skill_name}'。当前可用技能: {available}"

            meta = allowed_map[skill_name]
            if relative_path.strip() in ("", "SKILL.md"):
                try:
                    return catalog.get_skill_instruction(agent_name, skill_name)
                except Exception as exc:
                    return f"读取技能 '{skill_name}' 主手册失败: {exc}"

            # 校验子路径防路径穿越
            skill_root = meta.skill_dir.resolve()
            target_file = (skill_root / relative_path).resolve()
            try:
                target_file.relative_to(skill_root)
            except ValueError:
                return f"[SECURITY] 拒绝越权路径访问: '{relative_path}' 超出技能 '{skill_name}' 目录边界"

            def _read_subfile() -> str:
                if not target_file.is_file():
                    # 列出该技能目录下可用的子文件帮助模型自纠路径
                    siblings = [
                        str(p.relative_to(skill_root)).replace("\\", "/")
                        for p in sorted(skill_root.rglob("*.md"))
                    ][:30]
                    return (
                        f"文件不存在: {skill_name}/{relative_path}\n"
                        f"该技能目录下可用的 Markdown 文档: {', '.join(siblings)}"
                    )
                return target_file.read_text(encoding="utf-8")

            return await asyncio.to_thread(_read_subfile)

        return StructuredTool.from_function(
            coroutine=_read_skill_doc,
            name="skill__read_doc",
            description=(
                "读取已授权外部技能的完整手册（SKILL.md）或子目录指导文档（如 pipelines/、references/）。"
                "当当前技能手册提及需要配合其他技能（如 using-okl、okl-authoring、okl-deep-analysis）时，必须先调用此工具查阅规范。"
            ),
            args_schema=_ReadSkillDocInput,
        )

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._skill_catalog is None or self._factory is None:
            return []
        if agent_name in self._agent_tool_cache:
            return self._agent_tool_cache[agent_name]

        allowed_skills = self._skill_catalog.list_skills_for_agent(agent_name)
        if not allowed_skills:
            self._agent_tool_cache[agent_name] = []
            return []

        tools: List[BaseTool] = [self._build_read_doc_tool(agent_name)]
        for skill in allowed_skills:
            if skill.has_scripts:
                tools.extend(self._factory.create_tools_for_skill(skill))

        self._agent_tool_cache[agent_name] = tools
        return tools
