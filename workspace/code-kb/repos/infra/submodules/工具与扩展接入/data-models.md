---
title: 工具与扩展接入 数据模型
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - tools/registry.py:ToolProviderSpec
  - tools/registry.py:ToolProviderCatalog
  - tools/registry.py:AggregatedToolRegistry
  - tools/git_tools.py:_GitLogInput
  - tools/git_tools.py:_GitShowBatchInput
  - tools/git_tools.py:_GitCloneInput
  - tools/think_tools.py:_ReflectAndPlanInput
  - mcp/client_manager.py:McpClientManager
  - schemas/integration:McpServerConfig
  - schemas/integration:IntegrationManifest
  - skills/catalog_loader.py:SkillCatalog
  - skills/catalog_loader.py:SkillMetadata
  - skills/skill_loader.py:DeepAgentSkillLoader
confidence: high
status: active
---

# infra 数据模型
> 隶属 [[repos/infra/overview]]，仓级分层位置见 [[repos/infra/architecture]]。
> 本仓「工具与扩展接入」侧的核心管理对象为：**Provider 目录（注册态）**、**聚合注册器（装配态）**、**MCP 连接池（远程态）**、**技能目录（磁盘态）**；四者以"配置模型 `IntegrationManifest`"与"输出模型 `list[BaseTool]` / `list[str]`"作为共同交汇点。流程细节见 [[repos/infra/submodules/工具与扩展接入/feature-coupling]]。

## 管理对象

### 管理对象说明
按「注册发现域 / 装配调度域 / 远程服务域 / 磁盘技能域」四条边界划分：前两者对应 `tools/registry.py` 的目录与聚合器，后者分别对应 `mcp/` 与 `skills/`。这一划分来自文件与职责边界，具备较强代码可验证性；但"是否应将 Git 工具、反思工具各视为独立管理对象"属于设计粒度选择，本页采取"归入 Provider 目录的统一抽象"（低置信度，依据均为同构 ToolProvider 推断）。

### 管理对象
| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| ToolProviderCatalog（Provider 目录） | 进程级 Provider 注册表，保存元数据与已发现包集合 | `_specs: dict[str, ToolProviderSpec]`、`_discovered_packages: set[str]`（类属性） | 注册（装饰器）、发现（`discover`）、枚举启用项（`get_specs`）、重置（`reset`） |
| ToolProviderSpec（Provider 元数据） | `@dataclass(frozen=True)` 不可变规范 | `provider_id`、`provider_cls`、`priority=100`、`agents: tuple[str,...] \| None`、`enabled=True` | 只读；作为聚合器排序与过滤依据 |
| AggregatedToolRegistry（聚合注册器） | 实现 `ToolRegistryProtocol`，持有实例化后的 Provider 对 | `_providers: list[tuple[ToolProviderSpec, ToolProviderProtocol]]` | `build_from_catalog(packages, **deps)`、`get_tools_for_agent(agent_name)` |
| McpClientManager（MCP 连接池） | 管理多 MCP 服务连接与工具缓存 | `_server_configs`、`_global_mcps`、`_agent_mcps`、`_client`、`_all_tools: dict[server_id, list[BaseTool]]` | `startup`、`shutdown`、`get_tools_for_agent`、`get_all_tools_unfiltered` |
| SkillCatalog（技能目录） | 扫描并缓存 SKILL.md 元数据与正文，实施权限隔离 | `_global_skills`、`_agent_skills`、`_skill_metadata: dict[name, SkillMetadata]`、`_skill_bodies: dict[name, str]` | `list_skills_for_agent`、`get_skill_instruction`、`all_skill_names` |
| DeepAgentSkillLoader（技能目录适配器） | 把权限结果转换为目录路径列表 | `_skill_catalog` | `get_skill_dirs_for_agent(agent_name, extra_dirs, workspace_root)` |

### 关键数据结构

| 结构 | 关键字段 | 来源 |
|---|---|---|
| `SkillMetadata` | `name`、`description`、`skill_dir`、`markdown_path`、`has_scripts` | code:skills/catalog_loader.py:SkillCatalog._scan_skills() |
| `IntegrationManifest` | `mcpServers`、`mcpBindings.global_mcps`、`mcpBindings.agents`、`skills.dirs`、`skills.global`、`skills.agents` | code:schemas/integration |
| `McpServerConfig` | `transport`(stdio/sse/streamable_http)、`command`、`args`、`env`、`url`、`headers`、`timeout`(ms)、`enabled` | code:schemas/integration |
| `_GitLogInput` | `repo_path`、`limit`[1,100] 默认 20、`since`、`until`、`path_filter` | code:tools/git_tools.py |
| `_GitShowBatchInput` | `repo_path`、`commits[]`、`output_dir`、`max_chars_per_commit`[500,20000] 默认 4000 | code:tools/git_tools.py |
| `_GitCloneInput` | `repo_url`、`target_dir`、`branch`、`depth`(≥1) | code:tools/git_tools.py |
| `_ReflectAndPlanInput` | `thought`、`current_status`、`next_actions[]`(默认空列表) | code:tools/think_tools.py |

> 各 Git 工具入参 Schema 均以 `repo_path` 为必填锚点并逐一携带独立 pydantic 模型，形成"一工具一契约"的结构；完整清单见 [[repos/infra/submodules/工具与扩展接入/api-both]]。

### 管理对象关系图
```mermaid
classDiagram
    class ToolProviderCatalog {
        +dict _specs
        +set _discovered_packages
        +register_provider()
        +discover()
        +get_specs()
        +reset()
    }
    class ToolProviderSpec {
        +str provider_id
        +type provider_cls
        +int priority
        +tuple agents
        +bool enabled
    }
    class AggregatedToolRegistry {
        +list _providers
        +build_from_catalog()
        +get_tools_for_agent()
    }
    class McpClientManager {
        +dict _all_tools
        +startup()
        +get_tools_for_agent()
    }
    class SkillCatalog {
        +dict _skill_metadata
        +dict _skill_bodies
        +list_skills_for_agent()
        +get_skill_instruction()
    }
    class DeepAgentSkillLoader {
        +get_skill_dirs_for_agent()
    }
    class IntegrationManifest
    class McpServerConfig

    ToolProviderCatalog "1" o-- "0..*" ToolProviderSpec : 持有
    ToolProviderSpec --> AggregatedToolRegistry : 按 priority 排序后实例化
    IntegrationManifest "1" *-- "0..*" McpServerConfig : mcpServers
    IntegrationManifest --> McpClientManager : 构造入参
    McpClientManager --> AggregatedToolRegistry : 经 McpToolProvider 汇入
    IntegrationManifest --> SkillCatalog : skills 配置
    SkillCatalog --> DeepAgentSkillLoader : list_skills_for_agent 结果
    AggregatedToolRegistry ..> SkillCatalog : 互不相交的两条供给链
```

## 数据流与生命周期
1. **注册期**：装饰器写入 `ToolProviderSpec`（frozen，创建后不可变），重复 `provider_id` 直接失败。
2. **装配期**：`discover` → `get_specs` → 签名注入实例化 → `AggregatedToolRegistry`；MCP Provider 依赖外部先完成 `startup`。
3. **请求期**：`get_tools_for_agent(agent_name)` 双路径过滤（`spec.agents` + `mcpBindings`），再按 `tool.name` 去重。
4. **释放期**：`McpClientManager.shutdown()` 置空 `_client` 与 `_all_tools`；技能与内置工具的缓存常驻进程，仅 `reset()` 用于测试隔离。

## 一致性要点
- `SkillMetadata.skill_dir` 的父目录被 `DeepAgentSkillLoader` 反推为"扫描根"，因此元数据与磁盘布局强绑定。
- `_skill_bodies` 与 `_skill_metadata` 同键、同步写入，任一缺失即触发 `_SkillParseError`。
- `_all_tools` 以 `server_id` 为键与 `_server_configs` 对齐；绑定声明了不存在的 server 仅告警，不创建条目。
