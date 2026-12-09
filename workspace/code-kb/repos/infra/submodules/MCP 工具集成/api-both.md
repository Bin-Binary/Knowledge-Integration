---
title: MCP 工具集成接口清单
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/mcp/client_manager.py:McpClientManager.__init__()
  - sources/infra/mcp/client_manager.py:McpClientManager.startup()
  - sources/infra/mcp/client_manager.py:McpClientManager.shutdown()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_all_tools_unfiltered()
  - sources/infra/mcp/client_manager.py:McpClientManager._build_client_config()
  - sources/infra/mcp/client_manager.py:_McpConnectionError
  - sources/infra/mcp/client_manager.py:_McpAccessDeniedError
  - sources/infra/mcp/tool_provider.py:McpToolProvider.__init__()
  - sources/infra/mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - sources/infra/mcp/__init__.py
  - sources/infra/__init__.py
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
confidence: high
status: active
---

# 接口：MCP 工具集成
> 对外只有 **2 个类 6 个公开方法**：`McpClientManager`（`startup` / `shutdown` / `get_tools_for_agent` / `get_all_tools_unfiltered`）与 `McpToolProvider`（`__init__` / `get_tools_for_agent`）；其余 3 个方法是内部 helper，2 个异常类是本模块私有。上游定义见 [[repos/infra/submodules/MCP 工具集成/overview]]。

## 对外接口

### A. `McpClientManager`（MCP 客户端连接池，仓门面 `infra` 导出）

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| 构造 | `__init__(manifest: IntegrationManifest) -> None` | 从 manifest 快照服务配置与授权矩阵，**不做任何 IO**，此时尚未建连 | `manifest`：`mcpServers: Dict[str, McpServerConfig]`、`mcpBindings.global_mcps: List[str]`、`mcpBindings.agents: Dict[str, List[str]]` | 实例（`_client=None`、`_all_tools={}`） | [[repos/infra/api-depend]]（待创建） |
| 启动 | `async startup() -> None` | 装配客户端配置 → 构造 `MultiServerMCPClient` → **串行**逐服务 `await get_tools(server_name=...)` 并写入 `_all_tools[server_id]` | 无（读构造期快照） | `None`；副作用是填充 `_client` / `_all_tools` | 依赖 `langchain-mcp-adapters >= 0.1.0` |
| 停止 | `async shutdown() -> None` | 释放资源：`_client=None`、`_all_tools={}`（仅置空引用，不显式关闭底层会话） | 无 | `None` | —— |
| 按 Agent 取工具 | `async get_tools_for_agent(agent_name: str) -> List[BaseTool]` | 计算有效服务集 = `global_mcps ∪ agents[agent_name]`，拼接各服务缓存工具 | `agent_name`：**必须等于 `DeepWorkerSpec.worker_name`** | `list[BaseTool]`；无授权/无缓存时返回 `[]`（**从不抛异常**） | [[repos/infra/submodules/tools/api-both]] |
| 调试全量 | `async get_all_tools_unfiltered() -> List[BaseTool]` | 跳过授权过滤，平铺所有已发现工具（**仓内无调用点**，仅供调试/测试） | 无 | `list[BaseTool]` | —— |

> 线程/重入约束：三个 `async` 方法均无锁保护，`_all_tools` 为普通 `dict`；并发 `startup()` 会导致同一 `server_id` 的缓存互相覆盖。细节见 [[repos/infra/submodules/MCP 工具集成/constrains]]。

### B. `McpToolProvider`（自注册工具提供者，**不经仓门面导出**）

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| 注册 | `@ToolProviderCatalog.register_provider(provider_id="mcp_tools", priority=30)` | 模块导入即自注册；`agents=None` 表示不做目录级 Agent 过滤，交由内部过滤 | 装饰器参数（类级） | 类本身 | [[repos/infra/submodules/tools/api-both]] |
| 构造 | `__init__(mcp_manager: Optional[McpClientManager] = None) -> None` | 接收连接池；**形参名 `mcp_manager` 是装配契约**（`build_from_catalog` 按名注入） | `mcp_manager`：可选，缺省 `None` | 实例 | `AggregatedToolRegistry.build_from_catalog()` |
| 取工具 | `async get_tools_for_agent(agent_name: str) -> List[BaseTool]` | 委托给连接池；`mcp_manager is None` 时**直接返回 `[]`** | `agent_name` | `list[BaseTool]` | —— |

### C. 错误契约（本模块私有异常，父类 `AgentBusinessError`）

| 异常 | 触发点 | `error_code` | `user_friendly_hint` | `metadata` |
|---|---|---|---|---|
| `_McpConnectionError(server_id, detail)` | `startup()` 外层兜底：`MultiServerMCPClient(...)` 构造或循环外异常 → `_cleanup_resources()` 后抛出，`server_id="__init__"` | `integration.mcp_connection_error` | 外部工具服务暂时不可用，请稍后重试。 | `{server_id, detail}` |
| `_McpAccessDeniedError(agent_name, server_id)` | **无 raise 点**——越权访问当前只被静默跳过，不抛该异常 | `integration.mcp_access_denied` | 当前执行节点无权使用该外部工具服务，请联系管理员调整权限配置。 | `{agent_name, server_id}` |
| `ImportError`（标准库） | `startup()` 时 `MultiServerMCPClient is None`（未安装 `langchain-mcp-adapters`）且存在已启用服务 | —— | —— | —— |

> 单服务工具拉取失败**不进异常链**：只 `log.error` + `_all_tools.pop(server_id, None)`，属设计内的降级路径（见 [[repos/infra/submodules/MCP 工具集成/state-transition]]）。

### D. 内部 helper（非对外契约）

| 方法 | 语义 | 证据 |
|---|---|---|
| `_effective_mcps(agent_name) -> Set[str]` | 授权并集 `_global_mcps \| _agent_mcps.get(agent_name, set())`；**不支持 `"*"` 通配** | `client_manager.py:McpClientManager._effective_mcps()` |
| `_build_client_config() -> Dict[str, Dict[str, Any]]` | `enabled=False` 跳过；`entry["transport"]` 必填；`stdio` → `command`/`args`/`env`；非 `stdio` → `url`/`headers`/`timeout`（`float(cfg.timeout)/1000.0`） | `client_manager.py:McpClientManager._build_client_config()` |
| `_cleanup_resources() -> None` | 置空 `_client` 与 `_all_tools`（`shutdown()` 与异常兜底共用） | `client_manager.py:McpClientManager._cleanup_resources()` |

### E. 工具命名空间

本模块**不改写工具名**：远端 MCP 工具以服务端声明的原样 `tool.name` 进入聚合器。因此 MCP 工具与 `git__*` / `memory__*` / `think__*` 及 DeepAgents 原生保留名（`ls`、`read_file`、`execute`、`task`…）存在同名风险，去重/过滤发生在下游：

- 同名去重：`AggregatedToolRegistry.get_tools_for_agent()` 按 `priority` 升序先到先得 → `mcp_tools`(30) **输给** `think`(10)/`memory`(15)/`git`(20)。
- 原生保留名过滤：`DeepAgentRuntimeFactory._filter_non_conflicting_tools()` 直接丢弃并 `log warning`。
- 子智能体：`prepare_subagents()` 只注入 `SUBAGENT_INHERITED_READONLY_TOOLS` 白名单内的工具 → MCP 工具不会下发给内部子智能体。

## 调用方

- **仓内（静态注册）**：模块导入即被 `ToolProviderCatalog.register_provider` 收录；`infra.mcp` 在 `DEFAULT_TOOL_PACKAGES` 中，故 `ToolProviderCatalog.discover()` 会 `importlib` 导入本包触发注册 → [[repos/infra/submodules/tools/overview]]。
- **仓内（实例装配）**：`AggregatedToolRegistry.build_from_catalog(**available_dependencies)` 依据形参名 `mcp_manager` 注入连接池实例 → [[repos/infra/submodules/tools/api-both]]。
- **仓内（工具消费）**：`DeepAgentRuntimeFactory.build_worker()` 以 `spec.worker_name` 作为 `agent_name` 调聚合器取工具 → [[repos/infra/submodules/MCP 工具集成/feature-coupling]]。
- **跨仓（生命周期持有者）**：`McpClientManager` 的 `startup()` / `shutdown()` 在仓内无调用点，由上层容器创建并驱动（`SPEC.md` §4 记载上层 `McpToolAgent`：`ephemeral` 后端 + `enable_shell=False`）——具体调用点不在本仓，置信度：中，待上层仓 ingest 后补 [[repos/infra/api-depend]]。
- **调试/测试**：`get_all_tools_unfiltered()` 无仓内调用方（置信度：高，`grep` 仅命中定义处）。

## 关联
- 子模块定位与边界：[[repos/infra/submodules/MCP 工具集成/overview]]
- 生命周期状态机：[[repos/infra/submodules/MCP 工具集成/state-transition]]
- 耦合与解耦注意：[[repos/infra/submodules/MCP 工具集成/feature-coupling]]
- 硬约束与失败模式：[[repos/infra/submodules/MCP 工具集成/constrains]]
- 管理对象与数据结构：[[repos/infra/submodules/MCP 工具集成/data-models]]
