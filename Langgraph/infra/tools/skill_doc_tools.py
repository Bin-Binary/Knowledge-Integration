# infra/tools/skill_doc_tools.py
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.tools.registry import ToolProviderCatalog
from protocols.integration import SkillCatalogProtocol

logger = logging.getLogger(__name__)


class _ReadSkillDocInput(BaseModel):
    skill_name: str = Field(
        description="技能名称（必须从可用规程花名册中选取，如 'okl-ingest' 或 'okl-authoring'）"
    )
    doc_path: Optional[str] = Field(
        default=None,
        description="可选：技能目录下的相对子文件路径（如 'registry.yaml'、'references/directory-contract.md'）；留空则读取主入口 SKILL.md 并列出可用子文档目录",
    )


@ToolProviderCatalog.register_provider(provider_id="skill_doc_tools", priority=12)
class SkillDocToolProvider:
    """轻量级技能规程渐进式查阅工具提供者（纯粹基础设施，权限完全由 SkillCatalog 驱动）"""

    def __init__(self, skill_catalog: Optional[SkillCatalogProtocol] = None) -> None:
        self._catalog = skill_catalog

    def _read_skill_doc(
        self,
        agent_name: str,
        skill_name: str,
        doc_path: Optional[str] = None,
    ) -> str:
        if self._catalog is None:
            return "[SKILL_DISABLED] 外部技能目录未装配。"

        clean_skill = skill_name.strip()
        metas = {m.name: m for m in self._catalog.list_skills_for_agent(agent_name)}
        meta = metas.get(clean_skill)
        if meta is None:
            return f"未找到技能 '{clean_skill}' 或当前执行器无访问权限，可用技能: {list(metas.keys())}"

        skill_root = Path(meta.skill_dir).resolve()
        rel = (doc_path or "SKILL.md").strip().lstrip("/\\")
        target = (skill_root / rel).resolve()

        # 防路径穿越校验
        try:
            target.relative_to(skill_root)
        except ValueError:
            return f"[SECURITY] 拒绝越权访问技能目录外文件: '{doc_path}'"

        if not target.is_file():
            return f"技能 '{clean_skill}' 下不存在文件 '{rel}'"

        content = target.read_text(encoding="utf-8", errors="replace")

        # 若读取的是主入口 SKILL.md，自动附带该技能目录下的子文件清单，引导渐进式按需查阅
        if rel == "SKILL.md":
            sub_files = sorted(
                p.relative_to(skill_root).as_posix()
                for p in skill_root.rglob("*")
                if p.is_file() and p.name != "SKILL.md" and "__pycache__" not in p.parts
            )
            if sub_files:
                index_block = "\n".join(f"  - {f}" for f in sub_files[:40])
                content += (
                    f"\n\n---\n【渐进式查阅提示】`{clean_skill}` 目录下包含以下子契约/模板文件，"
                    f"如需了解细节可继续调用 `skill__read_doc(skill_name='{clean_skill}', doc_path='<相对路径>')`：\n"
                    f"{index_block}"
                )

        return content[:10000]

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._catalog is None:
            return []
        if not self._catalog.list_skills_for_agent(agent_name):
            return []

        # 使用原生闭包函数替代 functools.partial，确保 LangGraph ToolNode 的 get_type_hints 正常解析
        def _bound_read_skill_doc(skill_name: str, doc_path: Optional[str] = None) -> str:
            return self._read_skill_doc(agent_name, skill_name, doc_path)

        return [
            StructuredTool.from_function(
                func=_bound_read_skill_doc,
                name="skill__read_doc",
                description=(
                    "【渐进式读取外部技能规程（SOP）】传入 skill_name 读取主规程 SKILL.md 及子文档索引；"
                    "若主规程引用了子规程或同级子文件（如 registry.yaml、references/*.md），"
                    "可继续传入 doc_path 精准拉取全貌，无需一次性加载无关文档。"
                ),
                args_schema=_ReadSkillDocInput,
            )
        ]
