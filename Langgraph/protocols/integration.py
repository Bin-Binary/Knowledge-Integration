# protocols/integration.py
from typing import Protocol, runtime_checkable

from langchain_core.tools import BaseTool
from schemas.integration import SkillMetadata


@runtime_checkable
class SkillCatalogProtocol(Protocol):
    """外部技能目录协议：提供按权限隔离的技能元数据与指令查询"""

    def list_skills_for_agent(self, agent_name: str) -> list[SkillMetadata]:
        """仅返回该 Agent 有权访问的 Skill 元数据（name + description）"""
        ...

    def get_skill_instruction(self, agent_name: str, skill_name: str) -> str:
        """校验权限后返回 SKILL.md 正文（剥离 Frontmatter）；无权限抛出 AgentBusinessError"""
        ...


@runtime_checkable
class ToolRegistryProtocol(Protocol):
    """工具注册聚合协议：合并指定 Agent 的 MCP Tools 与受控 Skill 脚本执行 Tools"""

    async def get_tools_for_agent(self, agent_name: str) -> list[BaseTool]:
        """聚合该 Agent 有权访问的 MCP Tools 与受控 Skill 脚本执行 Tools"""
        ...
