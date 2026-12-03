# infra/skills/skill_loader.py
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional, Sequence

from protocols.integration import SkillCatalogProtocol

logger = logging.getLogger(__name__)


class DeepAgentSkillLoader:
    """
    技能目录适配器（桥接现有 SkillCatalog 权限配置与 DeepAgents 原生 SkillsMiddleware）：
    - 复用 SkillCatalog.list_skills_for_agent(agent_name) 的权限隔离结果；
    - 提取并去重合法技能目录路径，供 create_deep_agent(skills=...) 按需渐进式披露 SKILL.md。
    """

    def __init__(self, skill_catalog: Optional[SkillCatalogProtocol] = None) -> None:
        self._skill_catalog = skill_catalog

    def get_skill_dirs_for_agent(
        self,
        agent_name: str,
        *,
        extra_dirs: Sequence[str | Path] = (),
        workspace_root: Optional[str | Path] = None,
    ) -> List[str]:
        """
        返回指定 Agent 有权访问的技能根目录列表（POSIX 路径格式，兼容 DeepAgents SkillsMiddleware）：
        - 若配置了 workspace_root 且技能目录位于其内部，优先转换为相对虚拟根路径（如 "/skills"）；
        - 否则返回规范化后的绝对路径。
        """
        candidate_parents: List[Path] = []

        if self._skill_catalog is not None:
            allowed_skills = self._skill_catalog.list_skills_for_agent(agent_name)
            for meta in allowed_skills:
                # meta.skill_dir 指向 <skills_root>/<skill_name>，其父目录即为 SkillsMiddleware 扫描的 skills 根目录
                parent_dir = Path(meta.skill_dir).resolve().parent
                if parent_dir.is_dir() and parent_dir not in candidate_parents:
                    candidate_parents.append(parent_dir)

        for d in extra_dirs:
            p = Path(d).resolve()
            if p.is_dir() and p not in candidate_parents:
                candidate_parents.append(p)
            else:
                logger.warning("[DeepAgentSkillLoader] 指定的技能目录不存在，已跳过: %s", p)

        root_path = Path(workspace_root).resolve() if workspace_root else None
        formatted_dirs: List[str] = []

        for parent in candidate_parents:
            if root_path is not None:
                try:
                    rel = parent.relative_to(root_path).as_posix()
                    virtual_path = f"/{rel}" if rel and rel != "." else "/"
                    formatted_dirs.append(virtual_path)
                    continue
                except ValueError:
                    pass
            formatted_dirs.append(parent.as_posix())

        return formatted_dirs
