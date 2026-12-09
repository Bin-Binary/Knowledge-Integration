---
title: MCP 工具集成状态迁移
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/mcp/client_manager.py:McpClientManager.__init__()
  - sources/infra/mcp/client_manager.py:McpClientManager._build_client_config()
  - sources/infra/mcp/client_manager.py:McpClientManager.startup()
  - sources/infra/mcp/client_manager.py:McpClientManager.shutdown()
  - sources/infra/mcp/client_manager.py:McpClientManager._cleanup_resources()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - sources/infra/mcp/client_manager.py:_McpConnectionError
confidence: high
status: active
---

# 状态迁移规则：MCP 工具集成
> 本子模块有两个状态机：**管理器级**（`UNINITIALIZED → DISCOVERING → READY → CLOSED`，仅由 `startup()`/`shutdown()` 驱动）与**单服务级**（`DECLARED → CONFIGURED → DISCOVERED | EMPTY | DEGRADED`，由 `enabled` 开关与逐服务拉取结果决定）。关键点：单服务失败只降级不升级为整体失败，而整体失败会把 `CLOSED` 作为终态。

## 状态定义

### 对象 1：`McpClientManager` 实例（管理器级）

| 状态 | 语义 | 判定依据 | 初/终态 |
|---|---|---|---|
| `UNINITIALIZED` | 已构造但未建连，工具缓存为空 | `_client is None` 且 `_all_tools == {}`（`__init__` 之后） | **初态** |
| `NOOP` | manifest 中无任何 `enabled=true` 的服务，启动被整体跳过 | `_build_client_config()` 返回空 dict → `startup()` 直接 return | 终态（不可迁出，除非重新 `startup()`） |
| `DISCOVERING` | 客户端已构造，正在串行拉取各服务工具 | 处在 `startup()` 的 `for server_id in client_config` 循环内 | 瞬态 |
| `READY` | 至少尝试过所有服务，`_all_tools` 已按结果定型（可能为空） | `startup()` 正常返回 | 稳定态 |
| `CLOSED` | 资源已清空：`_client=None`、`_all_tools={}` | `shutdown()` 或 `startup()` 外层异常兜底 `_cleanup_resources()` 之后 | **终态**（只能重新 `startup()`） |
| `FAILED` | 客户端整体构造失败，抛 `_McpConnectionError(server_id="__init__")` | `startup()` 外层 `except Exception` 分支 | 终态（对象已清理为 `CLOSED` 语义，异常上抛调用方） |

### 对象 2：单个 MCP 服务 `server_id`（服务级）

服务状态由**四个字段的组合**表示，没有单一枚举字段：`cfg.enabled`（配置） / 是否进入 `client_config`（`_build_client_config()` 输出） / `_all_tools` 中该 key 是否存在 / key 对应列表是否为空。

| `enabled` | 进入 `client_config` | `_all_tools[server_id]` | 语义 | 是否可达 |
|---|---|---|---|---|
| `true` | 是 | 非空 `list` | `DISCOVERED`：已发现工具，可被授权 Agent 取用 | 合法（正向） |
| `true` | 是 | 空 `list`（key 存在） | `EMPTY`：服务连上了但没暴露工具（仅 `debug` 日志） | 合法 |
| `true` | 是 | key 不存在 | `DEGRADED`：拉取异常已降级 `pop`，取用时回落 `[]` | 合法（降级设计内） |
| `false` | 否 | key 不存在 | `DISABLED`：被 `enabled` 开关跳过（`info` 日志） | 合法 |
| `false` | 否 | key 存在 | —— | **不可达**（禁用服务不参与拉取；仅当运行期绕过 `startup()` 直接改快照才可能出现） |
| 任意 | 未调用过 `startup()` | key 不存在 | `UNINITIALIZED`：授权层看起来"已绑定"但实际无工具 | 合法（最常见误配现场） |
| 任意 | `startup()` 之后被 `_cleanup_resources()` 清空 | key 不存在 | `CLEARED` | 合法 |

> 注意：`cfg.enabled` 用 `getattr(cfg, "enabled", True)` 读取——**字段缺失视为启用**（fail-open），因此"忘了写 enabled"不会让服务停下。

## 状态机图

```mermaid
stateDiagram-v2
    direction LR
    [*] --> UNINITIALIZED: __init__(manifest)
    UNINITIALIZED --> NOOP: startup() 且 client_config 为空
    UNINITIALIZED --> DISCOVERING: startup() 且存在 enabled 服务
    UNINITIALIZED --> FAILED: startup() 且未安装 langchain-mcp-adapters(ImportError)

    state DISCOVERING {
        [*] --> S_CONFIGURED
        S_CONFIGURED --> S_DISCOVERED: get_tools 成功且工具数>0
        S_CONFIGURED --> S_EMPTY: get_tools 成功且工具数=0
        S_CONFIGURED --> S_DEGRADED: get_tools 抛异常(pop 缓存,继续下一服务)
        S_DISABLED --> [*]: enabled=false 未进入配置
        S_DISCOVERED --> [*]
        S_EMPTY --> [*]
        S_DEGRADED --> [*]
    }

    DISCOVERING --> READY: 所有服务尝试完毕
    DISCOVERING --> FAILED: MultiServerMCPClient 构造等循环外异常
    READY --> CLOSED: shutdown()
    FAILED --> CLOSED: _cleanup_resources() 后异常上抛
    CLOSED --> DISCOVERING: 再次 startup()
    CLOSED --> [*]
    NOOP --> CLOSED: shutdown()
```

## 迁移规则

### 管理器级

| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| `UNINITIALIZED` | `NOOP` | `startup()`，`_build_client_config()` 返回 `{}`（全部服务 `enabled=false` 或无配置） | `log.info("无已启用的 MCP 服务配置，跳过启动")`；`_client` 仍为 `None`；不抛异常 |
| `UNINITIALIZED` | `DISCOVERING` | `startup()` 且 `client_config` 非空、库已安装 | 构造 `MultiServerMCPClient(client_config)` 写入 `_client` |
| `UNINITIALIZED` | `FAILED` | `startup()` 且 `MultiServerMCPClient is None`（未安装 `langchain-mcp-adapters`） | 抛 `ImportError`（提示 `pip install langchain-mcp-adapters`）；**不做**资源清理 |
| `DISCOVERING` | `READY` | 循环正常结束 | `log.info("启动完成，已发现 N 个 MCP 服务的工具")`，N = `len(_all_tools)` |
| `DISCOVERING` | `FAILED` | 循环外异常（如 `MultiServerMCPClient(...)` 构造失败） | `log.error` → `_cleanup_resources()`（`_client=None`、`_all_tools={}`）→ 抛 `_McpConnectionError(server_id="__init__", detail=str(exc))` |
| `READY` | `CLOSED` | `await shutdown()` | `_cleanup_resources()` + `log.info("已释放所有 MCP 客户端资源")`；底层会话对象仅被置空引用，无显式 `close()` 调用 |
| `NOOP` | `CLOSED` | `await shutdown()` | 同上（幂等，重复清理无副作用） |
| `CLOSED` | `DISCOVERING` | 再次 `await startup()` | 重新构造客户端并重拉全部工具（`_all_tools` 重建，旧缓存已丢） |
| `READY` | `READY` | 重复 `startup()`（**非法但无防御**） | 覆盖 `_client` 与同名 `server_id` 缓存；并发时互相覆盖（last-write-wins），无锁、无告警 |

### 服务级（`DISCOVERING` 内部）

| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| 声明态 | `DISABLED` | `enabled is False` | `log.info(... 已禁用 (enabled=false)，跳过配置)`；不产生 `client_config` entry |
| 声明态 | `CONFIGURED` | `enabled` 为真（或字段缺失） | 按 `transport` 生成 entry：`stdio` 取 `command`/`args`/`env`；其它取 `url`/`headers`/`timeout`（ms→s 换算） |
| `CONFIGURED` | `DISCOVERED` | `await client.get_tools(server_name=server_id)` 返回非空 | `_all_tools[server_id] = list(server_tools)`；`log.info("已发现 N 个工具")` |
| `CONFIGURED` | `EMPTY` | 同上但返回空列表 | `_all_tools[server_id] = []`（**key 存在**）；`get_tools_for_agent` 时走 `debug` 日志分支 |
| `CONFIGURED` | `DEGRADED` | 拉取抛任意 `Exception` | `log.error("工具拉取失败（已降级跳过，不影响主服务启动）")` + `_all_tools.pop(server_id, None)`；**不中断循环** |
| `DISCOVERED`/`EMPTY` | `DEGRADED` | 再次 `startup()` 且该服务本次拉取失败 | 旧缓存被 `pop` 清除（上次的工具不会保留） |
| 任意 | `CLEARED` | `_cleanup_resources()`（`shutdown()` 或整体失败兜底） | `_all_tools` 整体替换为 `{}` |

## 迁移优先级与冲突

- **降级优先于整体失败**：单服务异常在内层 `try/except Exception` 内被吞并降级；仅**循环外**异常才升级为 `_McpConnectionError`。改这个结构（例如把 `get_tools` 外层 try 去掉）会让任一服务故障升级为全局启动失败。
- **`ImportError` 早于建连**：缺库检查发生在 `client_config` 判空之后、构造客户端之前——因此"manifest 全是禁用服务 + 未装库"不会报错，只会 `NOOP`。
- **无互斥**：`startup()` / `shutdown()` / `get_tools_for_agent()` 均无锁；并发 `startup()` 的最终状态是 last-write-wins，且可能出现「A 服务已被新循环覆盖、B 服务仍是旧缓存」的混合中间态（源码无任何防护，置信度：高）。
- **授权过滤发生在读侧而非写侧**：`_all_tools` 缓存的是**全部**服务工具，授权只在 `get_tools_for_agent()` 里按 `mcpBindings` 用 `.get()` 挑选——因此运行期改授权集合无需重启，改服务配置则需要重新 `startup()`。
- **终态**：`CLOSED` 与 `NOOP` 是稳定终态，任何迁出都必须经过一次新的 `startup()`；`FAILED` 之后对象已处于"资源清空"状态，调用方若不重建实例而直接重试 `startup()`，等价于从 `CLOSED` 冷启动。
- **竞争下的最终一致状态**：由于 `_all_tools` 只有「整表替换」与「单 key pop/覆盖」两种写，最坏情况是某个 `server_id` 停留在 `DEGRADED`（工具缺失）而管理器仍报 `READY`——**`READY` 不代表每个服务都 `DISCOVERED`**，这是最需要留意的语义差。
