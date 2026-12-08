---
title: 工具与扩展接入 子模块概览
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - tools/registry.py:ToolProviderCatalog.register_provider()
  - tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - tools/git_tools.py:GitToolProvider.get_tools_for_agent()
  - tools/think_tools.py:ThinkToolProvider.get_tools_for_agent()
  - mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - skills/catalog_loader.py:SkillCatalog.list_skills_for_agent()
  - skills/skill_loader.py:DeepAgentSkillLoader.get_skill_dirs_for_agent()
confidence: high
status: active
depends-on:
  - infra/submodules/deepagent运行时
---

# infra / 工具与扩展接入 子模块概览
> 本子模块是 Agent 能力的「供给层」：把本地函数、远端 MCP 服务、磁盘技能包三种异构能力，统一收敛成可被 Agent 按名装配的 `list[BaseTool]` 与技能目录，并对其施加优先级、权限、路径与审批约束。
> 上游只依赖 `protocols.integration` 契约（`ToolRegistryProtocol` / `SkillCatalogProtocol`）与 `schemas.integration` 配置模型，不感知具体 Agent 编排。
> 下游被 [[repos/infra/submodules/deepagent运行时/overview]] 消费，用于 `create_deep_agent(tools=..., skills=...)` 的装配入口。

## 模块定义
工具与扩展接入负责把 infra 仓内的内置工具插件、外部 MCP 服务工具与文件系统技能包，通过自注册目录 + 签名注入的方式发现、实例化、按 Agent 权限过滤并去重，最终以 LangChain `BaseTool` 列表和技能根目录列表两种形态对外供给。

## 子模块上下文
- 所属仓：[[repos/infra/overview]]，在仓级组织中对应「能力接入与扩展」节点；整体形态见 [[repos/infra/architecture]]。
- 仓内协作：本子模块产出的工具/技能集合由 DeepAgent 运行时装载，二者是「供给方 ↔ 消费方」单向依赖（`infra.tools`、`infra.skills`、`infra.mcp` 三个包即为默认自动发现范围）。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: 工具与扩展接入"]
    Self -->|供 tools/skills| Runtime["deepagent运行时 子模块"]
    Self -->|读配置| Manifest["schemas.integration: IntegrationManifest"]
    Self -->|打点| Obs["infra.observability: emit_component_status"]
```

## 模块职责与组织
```mermaid
graph TD
    Reg["registry: 自注册目录 + 聚合注册器<br/>发现/注入/去重"] --> Git["git_tools: 9 个受控 Git 工具<br/>路径白名单 + push 审批"]
    Reg --> Think["think_tools: 无副作用反思规划工具"]
    Reg --> McpP["mcp/tool_provider: MCP 适配 Provider"]
    McpP --> McpM["mcp/client_manager: 多服务连接池<br/>stdio/sse/streamable_http"]
    Skill["skills/catalog_loader: 技能目录扫描<br/>frontmatter + 权限隔离"] --> Sl["skills/skill_loader: 目录路径虚拟化<br/>桥接 SkillsMiddleware"]
```

## 名词解释
- ToolProvider：工具提供者，暴露 `get_tools_for_agent(agent_name)`（同步或异步）的最小实现单元，通过装饰器自注册。
- 自发现目录（ToolProviderCatalog）：进程级 Provider 注册表，按 package 递归 `walk_packages` 导入以触发装饰器注册。
- MCP：Model Context Protocol，外部工具服务协议；此处经 `langchain-mcp-adapters` 适配为 `BaseTool`。
- 技能（Skill）：以 `<skills_root>/<name>/SKILL.md` 组织的 Markdown 能力包，正文按需渐进披露。
- mcpBindings：配置中的 MCP 授权矩阵，分 `global_mcps` 与 `agents[agent]` 两层。

## 职责边界
**负责:**
- Provider 的注册、发现、依赖注入与优先级去重（`AggregatedToolRegistry`）。
- 内置工具的实现与安全护栏（路径白名单、非交互 Git 环境、push 审批标记）。
- MCP 客户端连接池的生命周期与按 server_id 的工具缓存。
- 技能包的扫描、frontmatter 解析、正文缓存、权限过滤与目录格式转换。

**不负责:**
- Agent 的编排、提示词与中间件装配（由 [[repos/infra/submodules/deepagent运行时/overview]] 负责，置信度:高）。
- 配置文件 `integrationagent.json` 的解析与顶层 schema 校验（由 `schemas.integration` 负责，置信度:高）。
- 外部 MCP 服务端自身的工具实现（由第三方服务负责，置信度:高）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `protocols.integration` | 工具注册器与技能目录契约 | [[repos/infra/api-surface]] |
| `schemas.integration` | `IntegrationManifest` / `McpServerConfig` / `SkillMetadata` | [[repos/infra/data-models]] |
| `langchain-core` / `langchain-mcp-adapters` | `BaseTool`、`StructuredTool`、`MultiServerMCPClient` | [[repos/infra/api-depend]] |
| `infra.exceptions` | 业务异常基类 `AgentBusinessError` | [[repos/infra/api-depend]] |

## 相关流程
- [[repos/infra/submodules/工具与扩展接入/feature-coupling]]（Provider 装配与权限过滤的动态耦合链）
- [[repos/infra/submodules/工具与扩展接入/api-both]]（对外工具面与对内扩展面）
- [[repos/infra/submodules/工具与扩展接入/constrains]]（安全与规格底线）
