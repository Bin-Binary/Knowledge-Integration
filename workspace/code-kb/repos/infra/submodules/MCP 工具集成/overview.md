---
title: MCP 工具集成（mcp）
type: overview
created: 2026-12-10
updated: 2026-12-10
repo: infra
confidence: high
status: active
sources:
  - sources/infra/mcp/client_manager.py:McpClientManager
  - sources/infra/mcp/client_manager.py:McpClientManager.startup()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - sources/infra/mcp/tool_provider.py:McpToolProvider
  - sources/infra/mcp/__init__.py
  - sources/infra/tools/registry.py:DEFAULT_TOOL_PACKAGES
  - sources/infra/README.md
  - sources/infra/SPEC.md
public-entry:
  - sources/infra/mcp/client_manager.py:McpClientManager.startup()
  - sources/infra/mcp/client_manager.py:McpClientManager.shutdown()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - sources/infra/mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
depends-on:
  - infra/tools
---

# infra / MCP 工具集成 子模块概览
> `infra/mcp` 是**外部 MCP 服务（Model Context Protocol）工具的接入层**：把 `integration.json` 里声明的 MCP 服务按 `enabled` 建连、按传输协议（`stdio`/`sse`/`streamable_http`）拉取工具列表，缓存为 `server_id → list[BaseTool]`，再按 `mcpBindings` 授权给指定 Agent。
> 对上层它只暴露两条缝：`McpClientManager`（连接池与工具缓存，仓门面导出）与 `McpToolProvider`（把连接池适配成 `@register_provider(provider_id="mcp_tools", priority=30)` 的自注册工具提供者）。
> 最容易被误判的一点：本模块**不负责生命周期**——`startup()`/`shutdown()` 在仓内无任何调用点，由上层容器注入；未 `startup()` 时 `get_tools_for_agent()` 静默返回 `[]`，不报错。

## 模块定义
`infra/mcp` 负责实现 `infra` 基础设施层中的**MCP 客户端连接池与 MCP 工具提供者**：以 `IntegrationManifest` 为唯一配置源，完成「服务配置 → 建连 → 工具发现 → 缓存 → 按 Agent 授权过滤」四步，最终向工具聚合器输出 `list[BaseTool]`。

## 子模块上下文
- 所属仓：[[repos/infra/overview]]；在仓级组织图中对应 **mcp（客户端连接池）** 节点，是 `infra` 三条扩展轨（`skills` / `tools` / `mcp`）中的「外部协议接入」轨。
- 与兄弟子模块的关系：
  - [[repos/infra/submodules/tools/overview]]：**双向包级耦合**。本模块用 `infra.tools.registry.ToolProviderCatalog.register_provider` 装饰器自注册；而 `tools` 的 `DEFAULT_TOOL_PACKAGES` 又显式包含 `"infra.mcp"`，在 `discover()` 时用 `importlib` 动态导入本包。循环依赖靠「`tools` 侧动态导入、`mcp` 侧模块级静态导入」这一不对称写法打破。
  - [[repos/infra/submodules/skills/overview]]：同源配置的兄弟。二者共用 `schemas.integration.IntegrationManifest`（技能读 `manifest.skills`，MCP 读 `manifest.mcpServers` / `manifest.mcpBindings`），但授权语义不对称——技能支持 `"*"` 通配，MCP **不支持**。
  - `infra.exceptions`：`AgentBusinessError` 基类提供方（`_McpConnectionError` / `_McpAccessDeniedError` 的父类）。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: MCP 工具集成"]
    Self -->|注册装饰器 import| Tools["兄弟子模块: tools 注册目录"]
    Tools -->|discover 动态导入 infra.mcp| Self
    Self -->|共用 IntegrationManifest| Skills["兄弟子模块: skills 权限目录"]
    Self -->|异常基类| Exc["infra.exceptions.AgentBusinessError"]
    Self -->|BaseTool 契约| LC["langchain_core.tools.BaseTool"]
    Self -->|MCP 协议客户端| Adapter["langchain_mcp_adapters.MultiServerMCPClient"]
```

## 模块职责与组织
两个职责单元：**连接池管理器**（协议、生命周期、缓存、授权过滤）与**工具提供者适配器**（把管理器接进工具注册体系）。

```mermaid
graph TD
    M["McpClientManager: 按 manifest 建连 / 发现工具 / 缓存 / 按 Agent 过滤"] --> CFG["_build_client_config(): enabled 开关 + 三协议 entry 装配"]
    M --> ST["startup()/shutdown(): 串行拉取 + 单服务降级 + 清理"]
    M --> Q["get_tools_for_agent(): global ∪ agents 并集授权"]
    P["McpToolProvider: provider_id=mcp_tools / priority=30"] --> M
    P --> R["ToolProviderCatalog 自注册（供 AggregatedToolRegistry 聚合）"]
```

## 名词解释
- **MCP（Model Context Protocol）**：外部工具/资源服务协议，支持 `stdio`（本地子进程）、`sse`、`streamable_http`（远程网关）三种传输。
- **`McpServerConfig`**：单个 MCP 服务配置项（仓外 `schemas.integration` 定义），可见字段 `transport` / `command` / `args` / `env` / `url` / `headers` / `timeout` / `enabled`。
- **`mcpBindings`**：授权矩阵，含 `global_mcps`（全 Agent 可见的服务集合）与 `agents`（Agent 名 → 服务集合）；实际生效集 = 两者**并集**。
- **`provider_id="mcp_tools"` / `priority=30`**：本模块在 `ToolProviderCatalog` 中的注册标识与优先级；数值越大越靠后，同名工具会被 `think`(10) / `memory`(15) / `git`(20) 抢占。
- **`agent_name`**：授权过滤的唯一键。仓内实际传入的是 `DeepWorkerSpec.worker_name`，因此 `mcpBindings.agents` 的 key 必须与 `worker_name` 完全一致。
- **降级（degrade）**：单个 MCP 服务工具拉取失败只 `pop` 该服务缓存并 `log error`，不影响其它服务与主服务启动。

## 职责边界
**负责:**
- 按 `IntegrationManifest` 解析 MCP 服务集合并装配 `MultiServerMCPClient` 配置（`enabled` 过滤、三协议字段分流、`timeout` 毫秒→秒换算）。（置信度：高）
- MCP 服务建连、工具发现、`server_id → tools` 缓存与清理。（置信度：高）
- 按 `mcpBindings` 做**服务级**授权过滤，输出 `list[BaseTool]`。（置信度：高）
- 以 `McpToolProvider` 将上述能力接入 `ToolProviderCatalog` 自注册体系。（置信度：高）

**不负责:**
- MCP 客户端的**生命周期编排**（谁在何时 `startup()` / `shutdown()`）：仓内无调用点，由上层容器负责（置信度：高，`grep startup(` 仅命中定义处；上层 `McpToolAgent` 见 `SPEC.md` §4，置信度：中）。
- **工具级**（单个 tool）授权与脱敏：只做服务级过滤，工具由远端服务自带 schema（置信度：高）。
- MCP 协议本身与 `BaseTool` 构造：由 `langchain-mcp-adapters` / `langchain_core` 提供（置信度：高）。
- 工具名去重、优先级抢占、与 DeepAgents 原生保留名冲突过滤：由 [[repos/infra/submodules/tools/overview]] 与 `DeepAgentRuntimeFactory` 负责（置信度：高）。
- 内部子智能体的工具注入：`SUBAGENT_INHERITED_READONLY_TOOLS` 白名单不含任何 MCP 工具，故子智能体**不继承** MCP 工具（置信度：高，见 `deepagent/subagents.py:prepare_subagents()`）。
- 高危工具的审批声明：本模块不给 MCP 工具挂任何 `requires_approval` 元数据（置信度：高）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langchain_mcp_adapters.client.MultiServerMCPClient`（第三方库，可选依赖） | MCP 多服务客户端：按 `transport` 建连并 `get_tools(server_name=...)` | [[repos/infra/api-depend]]（待创建，由 supplements stage 生成） |
| `schemas.integration.IntegrationManifest` / `McpServerConfig`（仓外 Pydantic 契约） | MCP 服务配置与授权矩阵的唯一来源 | [[repos/infra/api-depend]]（待创建，由 supplements stage 生成） |
| `langchain_core.tools.BaseTool` | 输出契约 | [[repos/infra/api-depend]]（待创建，由 supplements stage 生成） |
| `infra.exceptions.AgentBusinessError` | `_McpConnectionError` / `_McpAccessDeniedError` 的基类与 `error_code` 体系 | [[repos/infra/api-surface]]（待创建，由 supplements stage 生成） |
| [[repos/infra/submodules/tools/overview]] | `ToolProviderCatalog.register_provider` 自注册装饰器 + 聚合器装配 | [[repos/infra/submodules/tools/api-both]] |
| 远端 MCP 服务（运行期外部进程/网关） | 工具实现与 schema | ——（仓外，无法进一步追踪） |

## 相关流程
- 对外/内部接口清单与错误契约：[[repos/infra/submodules/MCP 工具集成/api-both]]
- 服务生命周期状态机（DECLARED→…→SHUTDOWN）：[[repos/infra/submodules/MCP 工具集成/state-transition]]
- 与 tools / skills / 子智能体白名单的耦合：[[repos/infra/submodules/MCP 工具集成/feature-coupling]]
- 硬约束与失败模式：[[repos/infra/submodules/MCP 工具集成/constrains]]
- 管理对象与数据结构：[[repos/infra/submodules/MCP 工具集成/data-models]]
