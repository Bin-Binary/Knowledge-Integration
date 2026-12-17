---
title: MCP 工具调用契约
type: contract
created: 2026-12-17
updated: 2026-12-17
repo: global
sources:
  - repos/Langgraph/infra/mcp/client_manager.py
  - repos/Langgraph/infra/mcp/tool_provider.py
  - repos/Langgraph/config/system_config.py:IntegrationConfig
  - repos/Langgraph/requirements.txt
  - repos/Langgraph/protocols
confidence: medium
status: partial
contract-kind: rpc
producer: []   # 对端待 ingest：MCP 外部工具服务端，未在本工作区 ingest
consumer:
  - Langgraph
version: v1
---

# 契约：MCP 工具调用契约

> 边界种类 **MCP（Model Context Protocol，JSON-RPC 风格）**，经 `langchain-mcp-adapters` 适配；消息标识：MCP server 清单 `mcpServers` 下按 `mcpBindings` 授权过滤后的工具调用；producer = 外部 MCP 服务端（**对端待 ingest**）→ consumer = Langgraph（故 `status: partial`）。

## 消息/接口标识

| 项 | 值 |
|---|---|
| 协议 | MCP（`langchain-mcp-adapters >= 0.1.0` 的 `MultiServerMCPClient`，`from langchain_mcp_adapters.client import MultiServerMCPClient`） |
| 客户端管理器 | `infra/mcp/client_manager.py:McpClientManager`（连接池管理器，适配 `>= 0.1.0`） |
| server 清单来源 | manifest 的 `mcpServers`（`Dict[str, McpServerConfig]`，注入到 `self._server_configs`） |
| 授权绑定 | `mcpBindings.global_mcps`（全局）+ `mcpBindings.agents[agent]`（按 Agent 授权）；有效集合 = `global_mcps ∪ agents[agent]`（`_effective_mcps()`） |
| 工具注册 | `infra/mcp/tool_provider.py`：`@ToolProviderCatalog.register_provider(provider_id="mcp_tools", priority=30)`，向 Agent 提供 `list[BaseTool]` |
| 错误码 | `integration.mcp_connection_error`（连接失败）、`integration.mcp_access_denied`（权限拒绝） |
| 宿主机依赖 | `IntegrationConfig.node_executable`（默认 `"node"`）——部分 MCP server 以 Node 子进程形态运行 |
| 缺依赖降级 | 未安装适配包时报错「未安装 'langchain-mcp-adapters'，请先执行 `pip install langchain-mcp-adapters` 后再启用 MCP 服务」 |

## Payload Schema

| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| `mcpServers` | Dict[str, McpServerConfig] | 是 | — | server 定义清单（**`McpServerConfig` 内部字段未逐一取证**，`confidence: low`） |
| `mcpBindings.global_mcps` | Set[str] | 否 | — | 对所有 Agent 生效的 server 集合 |
| `mcpBindings.agents[agent_name]` | Set[str] | 否 | — | 按 Agent 授予的 server 集合 |
| 工具集合 | `list[BaseTool]` | 是 | 按 `_effective_mcps(agent_name)` 过滤 | `get_tools_for_agent(agent_name)` 的返回值，注入 Agent 工具表 |
| 权限拒绝/连接失败 | 错误对象 | — | `integration.mcp_access_denied` / `integration.mcp_connection_error` | 单 server 失败按**单点容错**处理，不阻断其余工具与主对话链路 |

> 未取证：单次 MCP 工具调用的入参/出参 schema（由各 MCP server 自带，属动态面）、传输方式（stdio 与 HTTP 的判定字段）、`requires_approval` 在 MCP 工具 metadata 上的落位。

## Producer

- 对端 = **MCP 外部工具服务端**，未在本工作区 ingest → `producer` 留空，**不编造对端仓名**。
- 待接合记录落点：[[global/architecture/coverage]]（本页留痕见 `log.md`）。

## Consumer

- 消费方 = **Langgraph**：`infra/mcp/client_manager.py` + `infra/mcp/tool_provider.py`（`provider_id="mcp_tools"`、`priority=30`）。
  - 依赖清单与失败影响：[[repos/Langgraph/api-depend]]；适配层落点：[[repos/Langgraph/submodules/基础设施适配层/overview]]。
  - 工具装配与权限注入：[[repos/Langgraph/submodules/装配与接入网关/overview]]；协议与基类：[[repos/Langgraph/submodules/契约与协议层/overview]]。
  - 高危工具审批：若 MCP 工具带 `requires_approval`，进入 [[global/contracts/人工审批挂起恢复契约]]。

## 接收方发现证据

- **适配实现在位（高）**：`infra/mcp/client_manager.py` 导入 `MultiServerMCPClient`，并以 `self._server_configs`/`self._global_mcps`/`self._agent_mcps` 三处结构持有 server 清单与授权绑定；`_effective_mcps(agent_name)` 实现 `global ∪ agent` 合并。
- **装配自发现（高）**：`infra/mcp/tool_provider.py` 用 `@ToolProviderCatalog.register_provider(provider_id="mcp_tools", priority=30)` 注册，工具提供入口为 `get_tools_for_agent(agent_name)`（依赖 `Optional[McpClientManager]` 注入，缺省时返回空）。
- **错误码证据（高）**：client_manager 内两处 `error_code="integration.mcp_connection_error"` / `"integration.mcp_access_denied"`。
- **对端侧无证据**：各 MCP server 的地址、传输方式与工具契约不在本仓；对端仓未 ingest。

## 使用该契约的流程

- 流程清单权威位置：[[repos/Langgraph/candidate-flow]]（工具装载与 Agent 工具调用类流程）。
- deep-dive 后本节替换为 flows `#跨边界` 锚点双链；本轮不预置不存在的 flow 链接。
- **终检补链（Step #28）**：deep-dive 阶段已完成，「本轮不预置 flow 链接」的占位说明作废。本契约实际出现在以下流程页：
  - [[repos/Langgraph/flows/池化通用子代理执行链/主干流程|池化通用子代理执行链]]
  - [[repos/Langgraph/flows/宏观规划与 DAG 并发编排执行/主干流程|宏观规划与 DAG 并发编排执行]]
- 相邻契约：[[global/contracts/人工审批挂起恢复契约]]（`requires_approval` 工具的高危拦截）、[[global/contracts/LLM模型调用契约]]（同为外呼依赖）。

## 关联端到端场景（global use-cases · 反向链）

端到端被以下业务场景使用（与 `global/use-cases` 的引用关系双向可达）:

- [[global/use-cases/记忆召回与用户画像沉淀]]
