---
title: 工具与扩展注册 - 数据模型
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/tools/registry.py:ToolProviderSpec
  - infra/tools/registry.py:ToolProviderCatalog
  - infra/tools/registry.py:ToolProviderProtocol
  - infra/mcp/client_manager.py:McpClientManager
  - infra/skills/catalog_loader.py:SkillCatalog
  - infra/skills/skill_loader.py:DeepAgentSkillLoader
confidence: medium
status: active
---

# 工具与扩展注册 - 数据模型

> 本子模块无持久化实体，核心「数据」全部为进程内注册表结构与元数据描述；业务工具本身的入参模型归各 provider 页。

## 管理对象

### 管理对象说明
> OKL-USERINPUT: 按「注册表 / 聚合视图 / 扩展源」三条职责切分出四个管理对象；若按运行时视角（Agent 可见工具集合）或配置视角（integrationagent.json）划分，边界会不同。（低置信度）

### 管理对象

| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| `ToolProviderCatalog` | 全局工具提供者自发现目录，类级单例 | `_specs: dict[provider_id, ToolProviderSpec]`、`_discovered_packages: set[str]` | `register_provider` / `discover` / `get_specs` / `reset` |
| `ToolProviderSpec` | provider 元数据规范，`frozen dataclass` | `provider_id`、`provider_cls`、`priority`（默认 100，小者优先）、`agents`（`tuple` 或 `None`）、`enabled` | 只读；构造后不可变 |
| `AggregatedToolRegistry` | 聚合视图，实现 `ToolRegistryProtocol` | `_providers: list[(spec, instance)]` | `build_from_catalog`（类方法）/ `get_tools_for_agent(agent_name)` |
| `McpClientManager` | MCP 会话池与工具缓存 | `_server_configs: dict[str, McpServerConfig]`、`_global_mcps: set[str]`、`_agent_mcps: dict[str, set[str]]`、`_client: MultiServerMCPClient \| None`、`_all_tools: dict[server_id, list[BaseTool]]` | `startup` / `shutdown` / `get_tools_for_agent` / `get_all_tools_unfiltered` |
| `SkillCatalog` | 技能目录与权限视图 | `_global_skills: set[str]`、`_agent_skills: dict[str, set[str]]`、`_skill_metadata: dict[name, SkillMetadata]`、`_skill_bodies: dict[name, str]` | `list_skills_for_agent` / `get_skill_instruction` / `all_skill_names` |
| `DeepAgentSkillLoader` | 技能目录路径适配器 | `_skill_catalog: SkillCatalogProtocol \| None` | `get_skill_dirs_for_agent` |

### 关键外部结构（定义在 schemas/protocols 侧）

| 结构 | 关键字段 | 用途 |
|---|---|---|
| `ToolProviderProtocol` | `get_tools_for_agent(agent_name) -> list[BaseTool] \| Awaitable[...]` | provider 统一契约（`runtime_checkable`） |
| `ToolRegistryProtocol` | `get_tools_for_agent(agent_name)` | Agent 侧唯一依赖的聚合契约 |
| `McpServerConfig` | `transport`(stdio/sse/streamable_http)、`command`、`args`、`env`、`url`、`headers`、`timeout`(ms)、`enabled` | MCP server 连接配置 |
| `IntegrationManifest.mcpBindings` | `global_mcps: list[str]`、`agents: dict[str, list[str]]` | MCP 服务按 Agent 授权 |
| `SkillMetadata` | `name`、`description`、`skill_dir`、`markdown_path`、`has_scripts` | 技能元信息；`skill_dir` 的父目录即技能根 |
| `BaseTool` / `StructuredTool` | `name`、`description`、`args_schema`、`metadata` | 聚合与去重的键为 `name` |

### 管理对象关系图
```mermaid
classDiagram
    class ToolProviderCatalog {
        +_specs: Dict~str, ToolProviderSpec~
        +register_provider(provider_id, priority, agents, enabled)
        +discover(packages)
        +get_specs() List~ToolProviderSpec~
        +reset()
    }
    class ToolProviderSpec {
        +provider_id: str
        +provider_cls: Type
        +priority: int
        +agents: Optional~tuple~
        +enabled: bool
    }
    class AggregatedToolRegistry {
        -_providers: List~tuple~
        +build_from_catalog(packages, **deps)
        +get_tools_for_agent(agent_name) List~BaseTool~
    }
    class McpClientManager {
        +startup()
        +get_tools_for_agent(agent_name)
    }
    class SkillCatalog {
        +list_skills_for_agent(agent_name)
        +get_skill_instruction(agent_name, skill_name)
    }
    class DeepAgentSkillLoader {
        +get_skill_dirs_for_agent(agent_name, extra_dirs, workspace_root)
    }
    ToolProviderCatalog "1" o-- "0..*" ToolProviderSpec
    ToolProviderCatalog ..> AggregatedToolRegistry : build_from_catalog
    AggregatedToolRegistry "1" o-- "0..*" ToolProviderSpec
    McpClientManager ..> AggregatedToolRegistry : 作为 mcp_manager 注入
    SkillCatalog "1" o-- "0..*" SkillMetadata : _skill_metadata
    SkillCatalog --> DeepAgentSkillLoader : list_skills_for_agent
```

## 状态与生命周期要点
- `ToolProviderCatalog`：构造态（空）→ 导入期注册 → 装配期读取；无显式销毁，`reset()` 仅测试用。
- `McpClientManager`：`未启动`（`_all_tools` 空）→ `startup` 逐 server 填充 → `shutdown` 将 `_client`/`_all_tools` 置空；单 server 失败即从缓存移除（局部降级）。
- `SkillCatalog`：构造时一次性扫描落盘 → 之后只读；技能名重复时后者覆盖前者并告警。
- 全模块**无状态机转移**，故不设状态机页。
