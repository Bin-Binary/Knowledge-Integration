---
title: 工具与扩展注册
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - infra/mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - infra/skills/catalog_loader.py:SkillCatalog._scan_skills()
confidence: high
status: active
depends-on: []
---

# 工具与扩展注册（总览）

> 本子模块是 infra 的「能力供给层」：以装饰器自注册 + 目录自发现 + 依赖注入的方式，把内置工具、MCP 外部工具、技能（Skill）三类扩展统一收敛为一个 `ToolRegistryProtocol` 实现，向各 Agent 按名字与权限输出工具列表。

## 一句话定位
`AggregatedToolRegistry` 是唯一的聚合出口；`ToolProviderCatalog` 是唯一的注册表；provider 只负责「我有哪些工具」，registry 只负责「把谁的工具给哪个 Agent、同名谁赢」。

## 代码地图

| 关注点 | 关键实体 | 职责 |
|---|---|---|
| 注册表 | `ToolProviderCatalog`（类级 `_specs`） | `register_provider` 装饰器登记 `ToolProviderSpec`；`discover` 递归导入包触发注册；`get_specs` 按 priority 升序 |
| 聚合器 | `AggregatedToolRegistry` | `build_from_catalog` 反射构造 provider；`get_tools_for_agent` 聚合 + 同名去重 |
| 内置工具 | `GitToolProvider`、`ThinkToolProvider` | 产出 `git__*` 与 `think__reflect_and_plan` |
| MCP 扩展 | `McpClientManager` + `McpToolProvider` | 连接池拉取外部 server 工具并适配为 provider |
| 技能扩展 | `SkillCatalog`、`DeepAgentSkillLoader` | 扫描 `SKILL.md` 元信息、加载正文、向 DeepAgents 暴露技能根目录 |

## 架构要点
```mermaid
flowchart TD
    P[DEFAULT_TOOL_PACKAGES<br/>infra.tools / infra.skills / infra.mcp] --> D[ToolProviderCatalog.discover]
    D --> S[provider_id → ToolProviderSpec<br/>priority / agents / enabled]
    S --> B[AggregatedToolRegistry.build_from_catalog]
    B -->|inspect.signature 注入| I[provider 实例]
    I --> A[get_tools_for_agent(agent_name)]
    A --> N[按 tool.name 去重: 先到先得]
    N --> O[list[BaseTool]]
```

- **自注册**：provider 类上标注 `@register_provider(provider_id, priority, agents, enabled)` 即完成登记；重复 `provider_id` 直接 `ValueError`，不做静默覆盖。
- **零手工装配**：`build_from_catalog(**deps)` 依据 `__init__` 形参名匹配注入，registry 自身的依赖（如 `mcp_manager`）也是可注入参数；缺失必填依赖抛 `RuntimeError`。
- **优先级裁决**：`get_specs` 先按 `priority` 升序（数值小者优先），聚合时同名工具「先到先得」后被遮蔽，故高优先级 provider 天然胜出。
- **同步/异步统一**：provider 的 `get_tools_for_agent` 可返回 list 或 awaitable，registry 用 `inspect.isawaitable` 兼容两种模式。
- **保留名保护**：`DEEPAGENTS_RESERVED_TOOL_NAMES` 中的内置工具名不得被扩展覆盖，避免与框架内建能力撞名。
- **权限三层**：spec 级 `agents` 白名单（框架层）+ provider 内部 `allowed_agents` 过滤 + MCP/Skill 各自的 manifest 级绑定。

## 扩展一个新工具的最小路径
1. 新建 provider 类，`__init__` 声明所需依赖（形参名即注入键）；
2. 装饰 `@register_provider(provider_id=..., priority=...)`；
3. 落在 `DEFAULT_TOOL_PACKAGES` 覆盖的包内（且文件名不以 `_` 开头），即被 `discover` 自动导入；
4. 若需要额外依赖，在 `build_from_catalog` 调用点追加关键字参数。

## 上下位关系
- 上游装配与 Agent 构建：[[repos/infra/flows/工具聚合与注册发现/主干流程]]
- 直接协作子模块：[[repos/infra/submodules/工具与扩展注册/overview]]、[[repos/infra/submodules/工具与扩展注册/overview]]
- 接口细节：[[repos/infra/submodules/工具与扩展注册/api-both]]、约束：[[repos/infra/submodules/工具与扩展注册/constrains]]

## 相关页面

- [[repos/infra/submodules/工具与扩展注册/feature-coupling]]
- [[repos/infra/submodules/工具与扩展注册/data-models]]
