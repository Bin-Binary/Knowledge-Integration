---
title: MCP 工具集成特性耦合
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/mcp/tool_provider.py:McpToolProvider
  - sources/infra/mcp/tool_provider.py:McpToolProvider.__init__()
  - sources/infra/mcp/client_manager.py:McpClientManager._effective_mcps()
  - sources/infra/mcp/client_manager.py:McpClientManager.get_tools_for_agent()
  - sources/infra/tools/registry.py:DEFAULT_TOOL_PACKAGES
  - sources/infra/tools/registry.py:ToolProviderCatalog.discover()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory._filter_non_conflicting_tools()
  - sources/infra/deepagent/spec.py:SUBAGENT_INHERITED_READONLY_TOOLS
  - sources/infra/deepagent/subagents.py:prepare_subagents()
  - sources/infra/skills/catalog_loader.py:SkillCatalog._effective_skills()
confidence: high
status: active
---

# 特性耦合：MCP 工具集成
> 本子模块与外部**几乎没有直接调用边**——它靠 `provider_id` 装饰器、`mcp_manager` 形参名、`agent_name` 字符串、`tool.name` 字符串四种「名字契约」与 `tools` / `deepagent` / `skills` 隐式咬合；任一名字对不上，故障表现都是**静默少工具**而不是报错。

## 耦合关系图
```mermaid
flowchart LR
    B([本子模块: MCP 工具集成])
    T[tools 注册目录/聚合器]
    S[skills 权限目录]
    W[deepagent 运行时/子智能体]
    U[上层容器 app]
    A[远端 MCP 服务]

    B -- 装饰器静态 import --> T
    T -- discover() 动态导入 infra.mcp --> B
    U -- build_from_catalog(mcp_manager=...) 形参名注入 --> B
    U -- startup()/shutdown() 时序 --> B
    B -- agent_name = worker_name --> W
    W -- 同名去重 / 原生保留名过滤 --> B
    W -- 子智能体白名单不含 mcp --> B
    B -- 共用 IntegrationManifest --> S
    B -- MCP 协议 / 工具名由服务端决定 --> A
```

## 耦合的特性

### 1. `tools` 注册目录：双向包级耦合（循环 import 靠延迟导入打破）
- 对象：[[repos/infra/submodules/tools/overview]]
- 耦合点：本模块在**模块级**静态执行 `from infra.tools.registry import ToolProviderCatalog` 并立即用装饰器注册；而 `tools` 侧的 `DEFAULT_TOOL_PACKAGES = ("infra.tools", "infra.skills", "infra.mcp")` 又要求 `ToolProviderCatalog.discover()` 用 `importlib.import_module` 导入 `infra.mcp`。若 `tools` 也在模块级静态 import `infra.mcp`，两侧将互相 import 死锁。
- 结论：**禁止把 `infra.mcp` 改成在 `infra/tools/registry.py` 顶部静态 import**。（设计意图为推断，置信度：中）

### 2. `mcp_manager` 形参名：依赖注入的字符串契约
- 对象：`AggregatedToolRegistry.build_from_catalog(**available_dependencies)`
- 耦合点：`McpToolProvider.__init__(self, mcp_manager: Optional[McpClientManager] = None)` 的**形参名**必须与上层注入时的关键字名一致。因为该形参**有默认值**，`build_from_catalog` 的「必填形参缺失 → `RuntimeError`」保护对它**不生效**：名字写错不会报错，只会得到一个永远返回 `[]` 的 Provider。
- 反例对照：`GitToolProvider` 等若把形参改为必填，缺依赖会启动即失败——本模块是**静默失败型**。

### 3. `agent_name` 语义：与 `DeepWorkerSpec.worker_name` 同键
- 对象：`DeepAgentRuntimeFactory.build_worker()` / `prepare_subagents()`
- 耦合点：`build_worker()` 传给聚合器的是 `spec.worker_name`，本模块再用它查 `mcpBindings.agents`。因此 **`mcpBindings.agents` 的 key 必须是 `worker_name` 字面量**（不是 Agent 类名、不是路由节点名）。`SkillCatalog._effective_skills()` 也用同一个键，故「一个 worker 的 MCP 授权与技能授权必须写在同一把 key 上」——改名要两处同步。

### 4. `IntegrationManifest`：与 `skills` 共用配置源但授权语义不对称
- 对象：[[repos/infra/submodules/skills/overview]]
- 耦合点：两者都从 `schemas.integration.IntegrationManifest` 读权限（`manifest.mcpServers` / `manifest.mcpBindings` vs `manifest.skills`）。差异：`SkillCatalog._effective_skills()` 支持 `"*"` 通配自动全开，`McpClientManager._effective_mcps()` **只做集合并集**，写 `"*"` 会被当成一个普通 `server_id`（随后在 `get_tools_for_agent` 里命中 "绑定了不存在的 MCP 服务" 的 warning 并被跳过）。

### 5. `tool.name`：与其它 Provider 及 DeepAgents 原生工具共享名字空间
- 对象：`AggregatedToolRegistry.get_tools_for_agent()`、`DeepAgentRuntimeFactory._filter_non_conflicting_tools()`
- 耦合点：本模块原样透出远端工具名。聚合器按 `priority` 升序**先到先得**去重（`think`=10 → `memory`=15 → `git`=20 → `mcp_tools`=30），MCP 工具总是**最后**，因此最容易被同名工具 shadow；进入 DeepAgents 前还会被 `DEEPAGENTS_RESERVED_TOOL_NAMES`（`ls`/`read_file`/`write_file`/`edit_file`/`glob`/`grep`/`execute`/`task`/`write_todos`）过滤掉并 `log warning`。

### 6. 子智能体工具白名单：MCP 工具不继承
- 对象：`prepare_subagents()` + `SUBAGENT_INHERITED_READONLY_TOOLS`
- 耦合点：子智能体只拿白名单内的 8 个只读工具（`git__log`/`git__show_batch`/`git__status_diff`/`skill__read_doc`/`think__reflect_and_plan`/`memory__store_note`/`memory__search`/`memory__read_refs`），**不含任何 MCP 工具**。因此「主 Worker 能调某个 MCP 工具、子智能体调不到」是既定行为，不是 bug；若要放开必须同时改本模块工具命名与白名单。

### 7. 生命周期时序：`startup()` 必须先于首次取工具
- 对象：上层容器 ↔ `McpClientManager`
- 耦合点：`get_tools_for_agent()` 只读内存缓存 `_all_tools`，**不触发建连**。若上层在 `startup()` 之前/失败之后取工具，得到的是 `[]` 而非异常；反之 `shutdown()` 之后再取也是 `[]`。二者之间没有任何就绪标志、事件或锁，纯靠调用顺序约定。

## 耦合方式
- **协议级耦合**：`McpServerConfig.transport` 取值（`stdio` / `sse` / `streamable_http`）必须与 `MultiServerMCPClient` 支持的传输名逐字一致；`timeout` 语义为**毫秒**，本模块内部换算为秒（`float(cfg.timeout)/1000.0`）后交给客户端——配置侧单位写错就是 1000 倍误差。
- **配置耦合**：`enabled` 用 `getattr(cfg, "enabled", True)` 读，字段缺失默认启用（fail-open）；反之 `transport` 缺失会建出 `{"transport": None}` 的非法 entry。
- **事件/回调**：无。本模块不注册任何回调、不订阅事件总线、不并发任务——单向拉取式。
- **共享状态**：`_all_tools` 与 `_client` 是两个可变字段，被 `startup`/`shutdown`/`get_tools_for_agent` 三处读写，无锁。
- **方向性**：`tools → mcp`（发现/装配，被动）、`mcp → tools`（注册装饰器，静态），二者**双向**；`mcp → deepagent`（工具输出，单向）；`skills ↔ mcp` 无直接调用，仅**共享配置源**（旁路耦合）。

## 解耦边界与注意
- **改 `McpToolProvider.__init__` 形参名** → 必须同步上层 `build_from_catalog(mcp_manager=...)` 的注入名，否则工具静默消失（无异常、无报错，只有 `[]`）。这是本模块最高危的改动点。
- **改 `provider_id` 或 `priority`** → `provider_id` 重复会在 `register_provider` 抛 `ValueError`（启动期暴露）；`priority` 变更会改变同名工具归属，需回归 [[repos/infra/submodules/tools/feature-coupling]] 的优先级去重结论。
- **在 `infra/tools/registry.py` 顶部新增 `import infra.mcp`** → 与 `mcp → tools` 的静态 import 形成循环，需改为 `discover()` 内的动态导入。
- **改 `agent_name` 传递来源**（例如从 `spec.worker_name` 改成 Agent 类名）→ `mcpBindings.agents`、`manifest.skills.agents` 两处配置键同时失效，MCP 工具与技能一起消失。
- **改工具命名策略（加 `mcp__` 前缀）** → 需同步 `SUBAGENT_INHERITED_READONLY_TOOLS` 白名单（若希望子智能体可见）、`DEEPAGENTS_RESERVED_TOOL_NAMES` 过滤逻辑与所有依赖工具名的提示词/技能文档。
- **改 `startup()` 的执行时机或并发度** → 上层必须在取工具前完成 `await startup()`；若要并发拉取，需先给 `_all_tools` 加保护（当前串行 for 循环是唯一的安全前提）。
- **给 MCP 加工具级授权/审批** → 当前授权粒度只到「服务」，且不给工具挂 `requires_approval`；补审批应与 [[repos/infra/submodules/tools/constrains]] 的高危声明机制对齐，否则出现「git push 要审批、MCP 写操作不要审批」的不一致。（安全约定建议，置信度：中）
- **配置里写 `"*"` 想开全量 MCP** → 不支持，且只产生 warning 日志，容易被误认为生效（对齐 skills 语义前不要这样写）。
