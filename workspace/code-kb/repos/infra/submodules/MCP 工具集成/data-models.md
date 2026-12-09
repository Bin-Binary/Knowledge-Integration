---
title: MCP 工具集成数据模型
type: data-models
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/mcp/client_manager.py:McpClientManager.__init__()
  - sources/infra/mcp/client_manager.py:McpClientManager._build_client_config()
  - sources/infra/mcp/client_manager.py:McpClientManager.startup()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - sources/infra/mcp/tool_provider.py:McpToolProvider
  - sources/infra/tools/registry.py:ToolProviderSpec
  - schemas/integration:IntegrationManifest / McpServerConfig（仓外 Pydantic 契约，字段依本仓消费点反推）
confidence: high
status: active
---

# infra / MCP 工具集成 数据模型
> 本子模块的全部运行期状态只有 **5 个字段**（4 个集合/引用 + 1 张扁平 dict），全部在 `McpClientManager.__init__()` 里一次性定型；其中 `_server_configs` / `_global_mcps` / `_agent_mcps` 是配置快照（构造后不再变），只有 `_client` 与 `_all_tools` 会变化。深流程「数据结构」的完整定义归这里。

## 管理对象

### 管理对象说明
管理对象按「配置快照 → 授权视图 → 外部连接 → 工具缓存」四层数据职责划分，另加一个跨模块的注册投影（`ToolProviderSpec`）。需要说明：管理对象边界本身不唯一——若按进程边界切，只有 `MultiServerMCPClient` 一个对象；若按数据职责切（本页采用），则拆成下列 5 个。源码只能说明字段与读写点，**"哪个集合算一个管理对象"属架构意图**，本划分是按数据生命周期推断的（置信度：中）。

### 管理对象

| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| **MCP 服务目录**（`_server_configs: Dict[str, McpServerConfig]`） | manifest `mcpServers` 的**浅拷贝快照**，键为 `server_id`；构造后不再刷新，改配置需重建实例 | `server_id`（键）、`transport`、`command`、`args`、`env`、`url`、`headers`、`timeout`（毫秒）、`enabled`（缺省 `True`） | 只读遍历（配置装配、存在性校验） |
| **MCP 授权矩阵**（`_global_mcps: Set[str]` + `_agent_mcps: Dict[str, Set[str]]`） | manifest `mcpBindings` 的**去重集合化**副本；`agents` 的键是 Agent 名（仓内实际为 `worker_name`） | `global_mcps`（全局可见服务集）、`agents[agent_name]`（Agent 专属服务集） | 只读并集查询 `_effective_mcps(agent_name)` |
| **MCP 连接池客户端**（`_client: Optional[MultiServerMCPClient]`） | 第三方库的多服务客户端实例，`startup()` 时构造、`_cleanup_resources()` 时置空 | 不可观测（本模块不暴露其内部会话/transport 对象） | `startup()` 构造；`get_tools(server_name=...)` 间接调用；`shutdown()` 仅丢引用 |
| **MCP 工具缓存**（`_all_tools: Dict[str, List[BaseTool]]`） | `server_id → 该服务发现到的工具列表`；**缓存全部服务**（含未授权给任何 Agent 的），授权在读取侧过滤 | 键集合 = 成功拉取过（含 0 工具）的服务；值为 `BaseTool` 实例列表（对象在请求间共享） | 写入：`startup()` 逐服务赋值 / `pop` 降级；读取：`get_tools_for_agent()`、`get_all_tools_unfiltered()`；清空：`_cleanup_resources()` |
| **提供者注册投影**（`ToolProviderSpec`，属 `infra/tools` 域） | 本模块通过装饰器在全局目录留下的条目，是本模块唯一"跨模块可见"的数据 | `provider_id="mcp_tools"`、`provider_cls=McpToolProvider`、`priority=30`、`agents=None`、`enabled=True` | 注册（导入期一次，重复 → `ValueError`）、查询（`get_specs()` 按 priority 升序）、重置（`reset()`，仅测试） |

### 管理对象关系图
```mermaid
classDiagram
    class IntegrationManifest {
        +mcpServers: Dict~str, McpServerConfig~
        +mcpBindings: McpBindings
    }
    class McpBindings {
        +global_mcps: List~str~
        +agents: Dict~str, List~str~
    }
    class McpServerConfig {
        +transport: str
        +command: str
        +args: List~str~
        +env: Dict~str, str~
        +url: str
        +headers: Dict~str, str~
        +timeout: int  // 毫秒
        +enabled: bool = True
    }
    class McpClientManager {
        -_server_configs: Dict~str, McpServerConfig~
        -_global_mcps: Set~str~
        -_agent_mcps: Dict~str, Set~str~
        -_client: Optional~MultiServerMCPClient~
        -_all_tools: Dict~str, List~BaseTool~
        +startup()
        +shutdown()
        +get_tools_for_agent(agent_name)
        +get_all_tools_unfiltered()
        +_effective_mcps(agent_name)
        +_build_client_config()
        +_cleanup_resources()
    }
    class MultiServerMCPClient {
        +get_tools(server_name)
    }
    class McpToolProvider {
        -_mcp_manager: Optional~McpClientManager~
        +get_tools_for_agent(agent_name)
    }
    class ToolProviderSpec {
        +provider_id = "mcp_tools"
        +priority = 30
        +agents = None
    }

    IntegrationManifest "1" *-- "0..n" McpServerConfig : mcpServers
    IntegrationManifest --> McpBindings : mcpBindings
    McpClientManager ..> IntegrationManifest : 构造期快照(浅拷贝+集合化)
    McpClientManager "1" --> "0..1" MultiServerMCPClient : _client
    McpClientManager "1" *-- "0..n" McpServerConfig : _server_configs
    McpClientManager "1" o-- "0..n" McpBindings : _global_mcps / _agent_mcps
    McpToolProvider "1" --> "0..1" McpClientManager : _mcp_manager(注入)
    ToolProviderSpec "1" --> McpToolProvider : provider_cls
```

## 关键字段与装配形态

### `McpServerConfig` 可见字段（仓外契约，依消费点反推）
| 字段 | 类型（推断） | 使用点 | 语义/约束 |
|---|---|---|---|
| `transport` | `str` | 所有分支前置 | **必填**：`stdio` / `sse` / `streamable_http`；无默认值，缺失会透传 `None` |
| `enabled` | `bool` | `getattr(cfg, "enabled", True)` | 缺省 `True`（fail-open） |
| `command` | `str` | 仅 `stdio` | 缺失时回落 `""`（`cfg.command or ""`） |
| `args` | `List[str]` | 仅 `stdio` | 直接引用（不拷贝） |
| `env` | `Dict[str,str]` | 仅 `stdio` | 空则**不写入** entry（`if cfg.env`） |
| `url` | `str` | 非 `stdio` | 缺失时回落 `""`（`cfg.url or ""`） |
| `headers` | `Dict[str,str]` | 非 `stdio` | 空则**不写入** entry；否则 `dict(...)` 浅拷贝 |
| `timeout` | `int`（毫秒） | 非 `stdio` | `float(cfg.timeout)/1000.0` 换算成秒；`None` 时不写入 entry |

### 传给客户端的 entry 形态（`_build_client_config()` 输出）
```python
# stdio
{"transport": "stdio", "command": "<cmd>", "args": [...], "env": {...}?}
# sse / streamable_http
{"transport": "sse|streamable_http", "url": "<url>", "headers": {...}?, "timeout": <float 秒>?}
```
形态约束：`transport` 键**永远存在**；`env`/`headers`/`timeout` 是**可选键**（空值不出现），下游客户端据此区分"未配置"与"配成空"。整份 entry 只按 `enabled` 过滤，不做其它裁剪。

## 生命周期与所有权
| 数据 | 谁创建 | 谁变更 | 何时销毁 |
|---|---|---|---|
| `_server_configs` / `_global_mcps` / `_agent_mcps` | `McpClientManager.__init__(manifest)`（快照） | 不再变更 | 实例被回收 |
| `_client` | `startup()`（`MultiServerMCPClient(config)`） | `_cleanup_resources()` 置 `None` | `shutdown()` / 整体失败兜底 |
| `_all_tools` | `__init__` 初始化为 `{}`；`startup()` 逐服务写入 | 单服务 `pop`（降级）、整表替换（清理） | `_cleanup_resources()` |
| `McpToolProvider._mcp_manager` | 外部 `build_from_catalog(mcp_manager=...)` 按形参名注入 | 无（无 setter） | Provider 实例被回收 |
| `ToolProviderSpec`（`mcp_tools`） | 模块导入期的装饰器执行 | 仅 `ToolProviderCatalog.reset()` | 进程生命周期 |

> 所有权的关键结论：**数据全部归 `McpClientManager`，`McpToolProvider` 只是无状态转发器**（除一个注入引用外不持有任何数据）；因此排障时应始终检查 manager 的三个集合，而不是 provider。
