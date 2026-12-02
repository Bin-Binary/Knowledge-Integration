# schemas/integration.py
from pathlib import Path
from typing import Any, Dict, List, Optional, Literal
from pydantic import Field, ConfigDict, field_validator, model_validator, ValidationInfo
from schemas.base import ImmutableSchema


class McpServerConfig(ImmutableSchema):
    """单个 MCP 服务端接入配置"""
    model_config = ConfigDict(frozen=True, extra="ignore", str_strip_whitespace=True)

    transport: Literal["stdio", "sse", "streamable_http"] = Field(
        default="stdio",
        description="MCP 传输协议类型（stdio / sse / streamable_http）",
    )
    command: Optional[str] = Field(default=None, description="stdio 模式下启动子进程的命令")
    args: List[str] = Field(default_factory=list, description="stdio 模式下的命令行参数列表")
    env: Dict[str, str] = Field(default_factory=dict, description="stdio 模式下的额外环境变量")
    url: Optional[str] = Field(default=None, description="sse / streamable_http 模式下的服务端点 URL")
    headers: Dict[str, str] = Field(default_factory=dict, description="远程 MCP 网关 HTTP 请求头")
    timeout: Optional[int] = Field(default=30000, ge=100, description="远程调用超时时间（毫秒）")
    enabled: bool = Field(default=True, description="是否启用该 MCP 服务")


    @model_validator(mode="before")
    @classmethod
    def auto_infer_transport(cls, values: Any) -> Any:
        """当配置包含 url 但未显式指定 transport 时，自动推断为 sse"""
        if isinstance(values, dict):
            url = values.get("url")
            transport = values.get("transport")
            if url and not transport:
                values = {**values, "transport": "sse"}
        return values

    @field_validator("transport", mode="after")
    @classmethod
    def validate_transport(cls, v: str) -> str:
        allowed = {"stdio", "sse", "streamable_http"}
        if v not in allowed:
            raise ValueError(f"McpServerConfig.transport 必须为 {allowed} 之一，收到: '{v}'")
        return v


class SkillIsolationConfig(ImmutableSchema):
    """外部 Skill 扫描路径与权限隔离配置"""
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    dirs: List[str] = Field(default_factory=list, description="Skill 扫描根目录列表（支持相对路径或绝对路径）")
    global_skills: List[str] = Field(
        default_factory=list,
        alias="global",
        description="全局可见技能白名单（所有执行节点默认继承）",
    )
    agents: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="执行节点专属技能白名单，键名为 route_catalog.json 中定义的 target_node",
    )


class McpBindingConfig(ImmutableSchema):
    """MCP 服务权限隔离配置"""
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    global_mcps: List[str] = Field(
        default_factory=list,
        alias="global",
        description="全局可见 MCP 服务 ID 列表",
    )
    agents: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="执行节点专属 MCP 服务 ID 列表，键名为 target_node",
    )


class IntegrationManifest(ImmutableSchema):
    """integrationagent.json 统一扩展清单根节点模型"""
    mcpServers: Dict[str, McpServerConfig] = Field(
        default_factory=dict,
        description="MCP 服务声明字典，键名为全局唯一的 server-id",
    )
    skills: SkillIsolationConfig = Field(
        default_factory=SkillIsolationConfig,
        description="外部 Skill 扫描与权限隔离配置",
    )
    mcpBindings: McpBindingConfig = Field(
        default_factory=McpBindingConfig,
        description="MCP 服务权限隔离配置",
    )


class SkillMetadata(ImmutableSchema):
    """已发现的外部技能元数据"""
    name: str = Field(..., min_length=1, description="技能唯一标识名（须与 SKILL.md frontmatter 中的 name 一致）")
    description: str = Field(default="", description="技能功能简述（来源于 SKILL.md frontmatter）")
    skill_dir: Path = Field(..., description="技能所在目录的绝对路径")
    markdown_path: Path = Field(..., description="SKILL.md 文件的绝对路径")
    has_scripts: bool = Field(default=False, description="该技能目录下是否存在 scripts/ 子目录")


class PlanTodoItem(ImmutableSchema):
    """规划输出模型：Planner 为每个 target_node 生成的结构化 TODO 项"""
    step_id: int = Field(..., ge=1, description="步骤唯一递增编号（从 1 开始）")
    goal: str = Field(..., min_length=1, description="该步骤的具体目标描述")
    suggested_tool: Optional[str] = Field(default=None, description="建议使用的工具名称")
    expected_output_path: Optional[str] = Field(default=None, description="期望产出的目标文件路径")
