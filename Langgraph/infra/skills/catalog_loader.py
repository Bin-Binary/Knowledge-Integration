# infra/skills/catalog_loader.py
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from infra.exceptions import AgentBusinessError
from protocols.integration import SkillCatalogProtocol
from schemas.integration import IntegrationManifest, SkillMetadata

logger = logging.getLogger(__name__)

_YAML_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?\n)---\s*\n", re.DOTALL)


class _SkillParseError(AgentBusinessError):
    """技能文件解析异常"""

    def __init__(self, skill_name: str, detail: str) -> None:
        super().__init__(
            message=f"技能 '{skill_name}' 解析失败: {detail}",
            error_code="integration.skill_parse_error",
            user_friendly_hint=f"外部技能 '{skill_name}' 配置异常，请联系管理员检查。",
            metadata={"skill_name": skill_name, "detail": detail},
        )


class _SkillAccessDeniedError(AgentBusinessError):
    """技能越权访问异常"""

    def __init__(self, agent_name: str, skill_name: str) -> None:
        super().__init__(
            message=f"Agent '{agent_name}' 无权访问技能 '{skill_name}'",
            error_code="integration.skill_access_denied",
            user_friendly_hint="当前执行节点无权使用该技能，请联系管理员调整权限配置。",
            metadata={"agent_name": agent_name, "skill_name": skill_name},
        )


def _parse_frontmatter(markdown_text: str) -> Dict[str, str]:
    """解析 SKILL.md 顶部 YAML Frontmatter，返回 name 与 description 字段"""
    match = _YAML_FRONTMATTER_RE.match(markdown_text)
    if not match:
        raise ValueError("未找到有效的 YAML Frontmatter（须以 --- 包裹）")

    frontmatter_str = match.group(1)
    data = yaml.safe_load(frontmatter_str)

    if not isinstance(data, dict):
        raise ValueError("Frontmatter 须为 YAML 键值对格式")

    name = data.get("name")
    if not name or not isinstance(name, str) or not name.strip():
        raise ValueError("Frontmatter 中缺少有效的 'name' 字段")

    description = data.get("description", "")
    if not isinstance(description, str):
        description = str(description)

    return {"name": name.strip(), "description": description.strip()}


def _strip_frontmatter(markdown_text: str) -> str:
    """剥离 YAML Frontmatter，返回正文内容"""
    match = _YAML_FRONTMATTER_RE.match(markdown_text)
    if match:
        return markdown_text[match.end():]
    return markdown_text


class SkillCatalog(SkillCatalogProtocol):
    """
    外部技能目录加载器（实现 SkillCatalogProtocol）：
    1. 启动时解析 integrationagent.json 中的 skills.dirs；
    2. 遍历扫描 <dir>/*/SKILL.md，解析 YAML Frontmatter 提取 name 与 description；
    3. 按 skills.global 与 skills.agents 权限隔离配置控制可见性。
    """

    def __init__(
        self,
        manifest: IntegrationManifest,
        manifest_dir: Path,
    ) -> None:
        self._global_skills: set[str] = set(manifest.skills.global_skills)
        self._agent_skills: Dict[str, set[str]] = {
            agent: set(skills) for agent, skills in manifest.skills.agents.items()
        }
        self._skill_metadata: Dict[str, SkillMetadata] = {}
        self._skill_bodies: Dict[str, str] = {}

        scan_dirs = self._resolve_scan_dirs(manifest.skills.dirs, manifest_dir)
        for scan_dir in scan_dirs:
            self._scan_skills(scan_dir)

    @staticmethod
    def _resolve_scan_dirs(dirs: List[str], manifest_dir: Path) -> List[Path]:
        """将 skills.dirs 中的路径解析为绝对路径"""
        resolved: List[Path] = []
        for d in dirs:
            p = Path(d)
            if not p.is_absolute():
                p = manifest_dir / p
            p = p.resolve()
            if p.is_dir():
                resolved.append(p)
            else:
                logger.warning("[SkillCatalog] 扫描目录不存在，已跳过: %s", p)
        return resolved

    def _scan_skills(self, scan_dir: Path) -> None:
        """遍历扫描目录下所有子目录中的 SKILL.md"""
        for child in sorted(scan_dir.iterdir()):
            if not child.is_dir():
                continue
            skill_md = child / "SKILL.md"
            if not skill_md.is_file():
                continue

            try:
                text = skill_md.read_text(encoding="utf-8")
                fm = _parse_frontmatter(text)
            except Exception as exc:
                logger.error("[SkillCatalog] 解析失败: %s — %s", skill_md, exc)
                continue

            skill_name = fm["name"]
            if skill_name in self._skill_metadata:
                logger.warning(
                    "[SkillCatalog] 技能名 '%s' 重复，后者覆盖前者 (%s)",
                    skill_name,
                    child,
                )

            has_scripts = (child / "scripts").is_dir()
            self._skill_metadata[skill_name] = SkillMetadata(
                name=skill_name,
                description=fm["description"],
                skill_dir=child.resolve(),
                markdown_path=skill_md.resolve(),
                has_scripts=has_scripts,
            )
            self._skill_bodies[skill_name] = _strip_frontmatter(text)
            logger.info("[SkillCatalog] 已加载技能: '%s' (来自 %s)", skill_name, child)

    def _effective_skills(self, agent_name: str) -> set[str]:
        # 若配置了 "*" 通配符，所有已扫描到的 Skill 自动对全局开放，新增 Skill 目录无需改配置
        if "*" in self._global_skills:
            return set(self._skill_metadata.keys())

        agent_configured = self._agent_skills.get(agent_name, set())
        if "*" in agent_configured:
            return set(self._skill_metadata.keys())

        return self._global_skills | agent_configured


    def list_skills_for_agent(self, agent_name: str) -> list[SkillMetadata]:
        effective = self._effective_skills(agent_name)
        return [
            meta
            for name, meta in self._skill_metadata.items()
            if name in effective
        ]

    def get_skill_instruction(self, agent_name: str, skill_name: str) -> str:
        effective = self._effective_skills(agent_name)
        if skill_name not in effective:
            raise _SkillAccessDeniedError(agent_name, skill_name)

        if skill_name not in self._skill_bodies:
            raise _SkillParseError(skill_name, "技能正文不存在或加载失败")

        return self._skill_bodies[skill_name]

    @property
    def all_skill_names(self) -> set[str]:
        """调试属性：返回所有已加载的技能名"""
        return set(self._skill_metadata.keys())
