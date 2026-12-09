---
title: MCP 工具集成设计约束与规格
type: constraints
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - sources/infra/mcp/client_manager.py
  - sources/infra/mcp/tool_provider.py
  - sources/infra/tools/registry.py
  - sources/infra/deepagent/factory.py
  - sources/infra/deepagent/spec.py
  - sources/infra/__init__.py
confidence: high
status: active
---

# infra / MCP 工具集成 设计约束与规格
> 最不可违反的底线：**`infra/mcp` 是纯拉取式适配层——配置只来自 `IntegrationManifest`，故障一律降级而非上抛，任何"没生效"都表现为静默少工具而不是报错**。本页覆盖 MCP 服务接入、授权过滤、工具下发三条链路上的硬约束、失败模式与改动静默风险。

## 设计原则与约束缘由
- **单一配置源**：服务清单与授权矩阵全部来自仓外 `schemas.integration.IntegrationManifest`，本模块零硬编码服务、零默认服务（证据之外无 hidden default，置信度：高）。
- **故障降级不阻断**：MCP 是外部进程/网关，可用性不由本仓保证，故单服务拉取失败只 `pop` 缓存并 `log.error`，绝不影响主服务启动（源码注释 "已降级跳过，不影响主服务启动" 显式声明，置信度：高）。
- **连接池与注册体系分离**：`McpClientManager` 只管协议与缓存、不碰 `ToolProviderCatalog`；`McpToolProvider` 只管注册与转发、不做建连。二者靠注入拼装（置信度：高）。
- **配置键即契约**：`mcp_manager`（形参名）、`mcp_tools`（`provider_id`）、`agent_name`（=`worker_name`）、`server_id`（服务键）四类字符串是本模块全部对外耦合面，改动必须全链路同步（置信度：高）。
- 约束缘由中「为什么用 `MultiServerMCPClient` 而非自建会话管理」在仓内无设计记录，仅 `SPEC.md` 表述为「保留 + 适配」（置信度：低，不推断动机）。

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 8 |
| 功能特性约束 | [[#2. 功能特性约束]] | 11 |
| 业务规则约束 | [[#3. 业务规则约束]] | 12 |
| 规格约束 | [[#4. 规格约束]] | 4 |
| 硬件约束 | [[#5. 硬件约束]] | 0（不适用） |
| 安全约束 | [[#6. 安全约束]] | 4 |
| 版本限定约束 | [[#7. 版本限定约束]] | 2 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅三种传输 | `transport` 必须是 `stdio` / `sse` / `streamable_http`；其它值会被原样透传给客户端（本模块不做白名单校验） | code:mcp/client_manager.py:_build_client_config() | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| 场景支持 | `stdio` 与远程字段互斥 | `stdio` 只读 `command`/`args`/`env`；`url`/`headers`/`timeout` 在 `stdio` 下**被静默忽略**，反之远程传输不读 `command`/`args`/`env` | code:mcp/client_manager.py:_build_client_config() | [[repos/infra/submodules/MCP 工具集成/constrains#变更检查单]] |
| 场景支持 | 缺库即不可用 | 存在启用服务但未安装 `langchain-mcp-adapters` → `startup()` 抛 `ImportError`（提示 `pip install`），**不做**资源清理 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/api-depend]]（待创建） |
| 场景支持 | 全禁用等于不启用 | manifest 中无 `enabled=true` 服务 → `startup()` 记 `info` 后直接返回，管理器停在 `NOOP`，上层无任何报错 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 可配置参数 | `enabled` 缺省为真 | `getattr(cfg, "enabled", True)`：字段缺失视为启用（fail-open），想关闭必须显式写 `false` | code:mcp/client_manager.py:_build_client_config() | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| 可配置参数 | `timeout` 单位是毫秒 | 配置按毫秒书写，内部 `float(cfg.timeout)/1000.0` 换算为秒；且仅对非 `stdio` 传输生效 | code:mcp/client_manager.py:_build_client_config() | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| 可配置参数 | 授权 = 全局 ∪ Agent | 有效服务集 = `mcpBindings.global_mcps ∪ mcpBindings.agents[agent_name]`，**并集不做差集**，无法用 Agent 配置排除全局服务 | code:mcp/client_manager.py:_effective_mcps() | [[repos/infra/submodules/MCP 工具集成/api-both]] |
| 接口规格 | 取工具不建连 | `get_tools_for_agent()` 只读内存缓存，无网络/进程交互，因此**永不抛异常**，未授权或未启动一律 `[]` | code:mcp/client_manager.py:McpClientManager.get_tools_for_agent() | [[repos/infra/submodules/MCP 工具集成/api-both]] |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 配置零硬编码 | 服务地址、命令、凭据、授权全部来自 manifest；本模块不提供默认服务或默认 URL | 违反即失去多环境复用能力 | code:mcp/client_manager.py:McpClientManager.__init__() | [[repos/infra/submodules/MCP 工具集成/overview]] |
| 设计原则 | 建连与注册分离 | `McpClientManager` 不引用 `ToolProviderCatalog`；`McpToolProvider` 不引用 `MultiServerMCPClient` | 混合后无法单测连接池、且循环 import 风险上升 | code:mcp/tool_provider.py:McpToolProvider | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| 初始化恢复 | `startup()` 必须外部显式调用 | 仓内**无任何** `startup()` 调用点，生命周期归上层容器；未调用时管理器停在 `UNINITIALIZED` | MCP 工具全量静默缺失（无异常、无 warning，仅 provider 返回 `[]`） | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 初始化恢复 | 缺库检查在建连前 | 先判 `client_config` 是否为空，再判 `MultiServerMCPClient is None`，最后构造客户端 | 顺序反转会让"无启用服务"也抛 `ImportError` | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/api-depend]]（待创建） |
| 兼容性 | 适配 `langchain-mcp-adapters >= 0.1.0` | 依赖 `MultiServerMCPClient(config)` + `await client.get_tools(server_name=...)` 签名（`server_name` 关键字参数） | 客户端库升级改签名 → 建连期 `TypeError`，被外层兜底为 `_McpConnectionError(server_id="__init__")` | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/api-depend]]（待创建） |
| 兼容性 | manifest 字段名由仓外 schema 决定 | 顶层 `mcpServers`、`mcpBindings.global_mcps`、`mcpBindings.agents` 三个名字被本模块直接属性访问，不可在仓内改动 | schema 改名 → `AttributeError`（构造期即失败，非静默） | code:mcp/client_manager.py:McpClientManager.__init__() | [[repos/infra/api-depend]]（待创建） |
| 特性开关 | `enabled` 是唯一开关 | 服务级开关；关闭的服务既不建连也不产生缓存键 | 关闭后仍被 Agent 绑定时只产生 `debug` 日志，无告警 | code:mcp/client_manager.py:_build_client_config() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 特性开关 | 仓门面不导出 Provider | `infra/__init__.py` 只导出 `McpClientManager`；`McpToolProvider` 仅能从 `infra.mcp` 引用 | 上层 `from infra import McpToolProvider` 直接 `ImportError`；已由自注册兜住正常路径 | code:__init__.py:__all__ | [[repos/infra/submodules/MCP 工具集成/api-both]] |
| 回退策略 | 单服务降级不重试 | 拉取失败只 `log.error` + `pop` 缓存，**无重试、无退避、无重连**；恢复只能重新 `startup()` | 瞬时网络抖动会造成该服务整场会话无工具 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 回退策略 | 整体失败先清理再抛 | 循环外异常 → `_cleanup_resources()` → 抛 `_McpConnectionError`；不留半初始化对象 | 清理缺失会残留旧 `_client`，后续 `get_tools_for_agent` 可能返回过期工具 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/constrains#变更检查单]] |
| 场景级联 | `shutdown()` 仅置空引用 | `_cleanup_resources()` 只把 `_client=None`、`_all_tools={}`，**不显式关闭**底层会话/子进程 | 长驻宿主中可能留下 `stdio` 子进程或 HTTP 连接（依赖客户端库与 GC，置信度：低） | code:mcp/client_manager.py:McpClientManager._cleanup_resources() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 越权是静默跳过 | 未绑定的服务在 `get_tools_for_agent()` 里被 `continue`，**不抛** `_McpAccessDeniedError`（该类定义了但无 raise 点） | 上层无法区分"无权"与"无工具"，排障只能看 `debug` 日志 | code:mcp/client_manager.py:_McpAccessDeniedError | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| 业务逻辑 | 绑定不存在的服务只警告 | `server_id not in _server_configs` → `log.warning("绑定了不存在的 MCP 服务")` 后跳过 | 配置拼写错误不阻断启动，只在日志里留痕 | code:mcp/client_manager.py:McpClientManager.get_tools_for_agent() | [[repos/infra/submodules/MCP 工具集成/constrains#变更检查单]] |
| 业务逻辑 | 不支持 `"*"` 通配 | 与 `SkillCatalog._effective_skills()` 不同，`_effective_mcps()` 只做集合并集；`"*"` 会被当成普通 `server_id` | 写 `"*"` 想全开 → 只得到「绑定不存在服务」warning，工具数为 0 | code:mcp/client_manager.py:_effective_mcps() | [[repos/infra/submodules/skills/overview]] |
| 业务逻辑 | 空授权集立即返回 | 有效服务集为空时 `return []`，不遍历、不日志 | —— | code:mcp/client_manager.py:McpClientManager.get_tools_for_agent() | [[repos/infra/submodules/MCP 工具集成/api-both]] |
| 业务逻辑 | 授权粒度只到服务 | 不能按单个 tool 名授权/屏蔽；服务暴露多少工具就下发多少 | 远端服务新增高危工具会**自动**进入 Agent 工具集 | code:mcp/client_manager.py:McpClientManager.get_tools_for_agent() | [[repos/infra/submodules/MCP 工具集成/constrains#6. 安全约束]] |
| 迁移规则 | `startup()` 可重复调用 | 无状态守卫，重复调用会重建客户端并覆盖同名 `server_id` 缓存（上次成功拉到的工具可能变少） | 误调用导致工具集缩水，且无告警 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 并发 | 全模块无锁 | `startup()`/`shutdown()`/`get_tools_for_agent()` 无锁；`_all_tools` 为普通 `dict` | 并发 `startup()` 出现「部分服务新缓存 + 部分旧缓存」的混合态；并发 `shutdown()` 与取工具可能出现"取到一半被置空" | code:mcp/client_manager.py:McpClientManager | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 并发 | 工具对象共享引用 | 缓存写入用 `list(server_tools)`（浅拷贝容器），`BaseTool` 实例本身在多次请求间共享 | 若下游修改工具对象（如覆写 `name`/`args`）会污染其它 Agent 的视图 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| 可靠性 | `READY` ≠ 每服务可用 | 启动成功只代表"全部尝试过"，`DEGRADED` 服务与 `EMPTY` 服务在管理器视角都表现为"启动完成" | 以 `READY` 判定健康会漏报工具缺失；无健康检查接口、无重连 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 资源内存 | 工具缓存全量常驻 | `_all_tools` 在管理器生命周期内常驻，保存全部服务全部工具（含未被授权的） | 大型 MCP 服务群会持续占用内存；无上限、无淘汰 | code:mcp/client_manager.py:McpClientManager.__init__() | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| 取舍缺陷 | 越权异常未接线 | `_McpAccessDeniedError` 有完整 `error_code`/提示语但无使用点，属"预留未启用" | 安全审计拿不到越权事件（见 §6） | code:mcp/client_manager.py:_McpAccessDeniedError | [[repos/infra/submodules/MCP 工具集成/constrains#6. 安全约束]] |
| 取舍缺陷 | `args`/`headers` 直接引用 | `entry["args"] = cfg.args`（不 `list()`）、`entry["headers"] = dict(cfg.headers)`（浅拷贝） | 运行期改 `cfg.args` 可能影响已传入客户端的 entry（实际是否被客户端复制取决于库实现，置信度：低） | code:mcp/client_manager.py:_build_client_config() | [[repos/infra/submodules/MCP 工具集成/data-models]] |

### 迁移规则矩阵
| 迁移方向 | 条件 | 动作 | 约束 | 来源 | 关联 |
|---|---|---|---|---|---|
| `CONFIGURED → DISCOVERED` | 远端 `get_tools` 成功且工具数 > 0 | 写 `_all_tools[server_id]` | 必须 `list(...)` 包裹，避免直接持有库内部迭代器 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| `CONFIGURED → DEGRADED` | 拉取抛任意异常 | `log.error` + `pop` | 不允许 break/raise（会升级为整体失败） | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| `DISABLED → CONFIGURED` | 运行期把 `enabled` 改真 | 需重新 `startup()` 才生效（构造期快照） | 改 manifest 不会自动重连 | code:mcp/client_manager.py:McpClientManager.__init__() | [[repos/infra/submodules/MCP 工具集成/constrains#取值变更影响]] |
| `任意 → CLEARED` | `shutdown()` 或整体失败兜底 | `_all_tools = {}` | 清理幂等，重复调用安全 | code:mcp/client_manager.py:McpClientManager._cleanup_resources() | [[repos/infra/submodules/MCP 工具集成/state-transition]] |

## 4. 规格约束

> 代码中**不存在** `MAX_*` / `SPEC_*` 形式的容量常量（`infra/mcp/` 两个文件均无），因此本模块对服务数、工具数、并发数均无编译期上限；下表列出实际起作用的隐性规格。

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | MCP 服务数量 | 无上限（= manifest 中 `mcpServers` 条目数） | 运行时可配 | 无超限保护；数量线性放大启动耗时与内存 | code:mcp/client_manager.py:McpClientManager.startup() | 代码未定义上限 | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| 性能 | 启动时延 | Σ 各启用服务 `get_tools` 往返耗时（**串行 for 循环**） | 不可并发配置 | 无全局超时；单服务慢即整体启动慢 | code:mcp/client_manager.py:McpClientManager.startup() | 单服务超时仅在非 `stdio` 传输下由 `timeout` 字段约束（毫秒→秒） | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| 性能 | 取工具时延 | O(授权服务数)，纯内存拼接 | —— | —— | code:mcp/client_manager.py:McpClientManager.get_tools_for_agent() | 无缓存再计算、无排序 | [[repos/infra/submodules/MCP 工具集成/api-both]] |
| 内存 | 工具缓存 | 全部服务全部工具常驻 | —— | 无淘汰、无上限 | code:mcp/client_manager.py:McpClientManager.__init__() | `get_all_tools_unfiltered()` 会一次性平铺全部工具 | [[repos/infra/submodules/MCP 工具集成/data-models]] |

## 5. 硬件约束

不适用：本子模块是纯 Python 软件适配层，无板型/寄存器/硬件开关依赖；其"硬件"侧等价物是外部 MCP 服务的进程/网关可用性，已在 §2「回退策略」与 [[repos/infra/submodules/MCP 工具集成/state-transition]] 覆盖。

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 凭据经 manifest 明文透传 | `stdio` 的 `env`、远程的 `headers` 由配置直接下发，本模块**不做加密、不做脱敏、不记日志** | code:mcp/client_manager.py:_build_client_config() | 凭据落在 `integration.json` 与进程环境中，权限靠部署侧控制 | [[repos/infra/api-depend]]（待创建） |
| 无工具级审批声明 | 本模块不给 MCP 工具挂 `requires_approval` 元数据（对比 `git__push` 会声明高危），远端写操作类工具直接可用 | code:mcp/tool_provider.py:McpToolProvider.get_tools_for_agent() | 高危外部操作可被 LLM 直接调用，无人审门 | [[repos/infra/submodules/tools/constrains]] |
| 越权无异常、无审计 | `_McpAccessDeniedError` 未接线，越权访问只表现为"没有工具"，且不打 `warning`（`debug` 级） | code:mcp/client_manager.py:_McpAccessDeniedError | 越权尝试无法从日志/错误码回溯 | [[repos/infra/submodules/MCP 工具集成/constrains#3. 业务规则约束]] |
| 远端输入输出不过滤 | MCP 工具的入参与返回内容不经 `InputSanitizationPipeline` / 质量评估，直接进入 LLM 上下文 | code:mcp/tool_provider.py:McpToolProvider | 恶意/脏数据可经外部工具注入对话上下文 | [[repos/infra/overview]] |

## 7. 版本限定约束

| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| 客户端库版本 | 仅在类 docstring 声明「适配 `langchain-mcp-adapters >= 0.1.0`」，代码内**无版本探测/兼容分支** | 无记录 | code:mcp/client_manager.py:McpClientManager | [[repos/infra/api-depend]]（待创建） |
| 无 MCP 协议版本协商 | 协议版本、能力协商全部交给客户端库默认行为，本模块不读取/不透传协议版本字段 | 无记录 | code:mcp/client_manager.py:McpClientManager.startup() | [[repos/infra/submodules/MCP 工具集成/constrains#变更检查单]] |

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 修改 `McpToolProvider.__init__` 形参名 | 上层 `build_from_catalog(mcp_manager=...)` 注入名、`AggregatedToolRegistry` 签名匹配逻辑 | 设计原则/初始化恢复 | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| 修改 `provider_id` 或 `priority` | 目录唯一性（重复 → `ValueError`）、同名工具去重归属（30 落后于 10/15/20） | 业务规则/特性开关 | [[repos/infra/submodules/tools/api-both]] |
| 修改工具命名（加前缀/改名） | `DEEPAGENTS_RESERVED_TOOL_NAMES` 过滤、`SUBAGENT_INHERITED_READONLY_TOOLS` 白名单、上层提示词与技能文档 | 业务规则/兼容性 | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| 修改 `_effective_mcps()` 授权算法 | `mcpBindings` 语义、与 `SkillCatalog` 的 `"*"` 通配差异、上层 Agent 可见性回归 | 业务逻辑/特性开关 | [[repos/infra/submodules/skills/overview]] |
| 修改 `transport` 分支字段 | 三传输字段矩阵（`stdio` vs 远程）、`timeout` 毫秒→秒换算、`headers` 透传 | 场景支持/可配置参数 | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| 修改 `startup()` 的 try/except 层级 | 单服务降级是否被误升级为整体失败；`_cleanup_resources()` 是否仍在抛错前执行 | 回退策略/可靠性 | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| `startup()` 改为并发拉取 | `_all_tools` 需加锁；`_client` 构造与缓存的可见性；异常聚合方式 | 并发 | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| 升级 `langchain-mcp-adapters` | `MultiServerMCPClient` 构造签名、`get_tools(server_name=...)` 关键字、返回类型是否仍可 `list()` | 兼容性/版本限定 | [[repos/infra/api-depend]]（待创建） |
| 修改 `schemas.integration` 的 MCP 段 | `mcpServers` / `mcpBindings.global_mcps` / `mcpBindings.agents` / `enabled` / `timeout` 五处属性访问 | 兼容性/业务逻辑 | [[repos/infra/api-depend]]（待创建） |
| 把 `infra.mcp` 改成 `tools` 顶部静态 import | 与 `mcp → tools` 的静态 import 形成循环；应保持 `discover()` 内动态导入 | 设计原则/场景级联 | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |

## 取值变更影响
| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `enabled: true → false` | 重启进程（`__init__` 快照）或重新 `startup()` | 该服务不建连；已绑定该服务的 Agent 工具集静默缩水（无 warning） | [[repos/infra/submodules/MCP 工具集成/state-transition]] |
| `transport` 变更 | 重新 `startup()` | entry 字段整体切换；原传输专属字段被忽略（如 `stdio → sse` 后 `command`/`args`/`env` 失效） | [[repos/infra/submodules/MCP 工具集成/data-models]] |
| `timeout` 变更 | 重新 `startup()` | 仅影响非 `stdio` 传输的请求超时；单位毫秒，写错量级即 1000 倍偏差 | [[repos/infra/submodules/MCP 工具集成/constrains#1. 业务场景约束]] |
| `mcpBindings.global_mcps` 变更 | 无需重启（读侧过滤） | 所有 Agent 的有效服务集即时变化 | [[repos/infra/submodules/MCP 工具集成/api-both]] |
| `mcpBindings.agents.<key>` 变更 | 无需重启 | 仅对应 `worker_name` 的 Worker 受影响；key 与 `worker_name` 不一致则该行完全无效 | [[repos/infra/submodules/MCP 工具集成/feature-coupling]] |
| `provider_id` / `priority` 变更 | 进程重启（装饰器在导入期执行） | 聚合器去重归属、工具可见性；`provider_id` 冲突直接启动失败 | [[repos/infra/submodules/tools/api-both]] |
| 远端服务工具清单变更 | 重新 `startup()` | 缓存整体刷新；不重启则仍旧下发旧工具集 | [[repos/infra/submodules/MCP 工具集成/state-transition]] |

## 约束影响的页面
| 约束 | 影响页面 |
|---|---|
| §1 场景支持（三传输字段矩阵） | [[repos/infra/submodules/MCP 工具集成/api-both]]、[[repos/infra/submodules/MCP 工具集成/data-models]] |
| §2 初始化恢复/回退策略 | [[repos/infra/submodules/MCP 工具集成/state-transition]]、[[repos/infra/submodules/MCP 工具集成/overview]] |
| §3 业务逻辑（授权/命名/去重） | [[repos/infra/submodules/MCP 工具集成/feature-coupling]]、[[repos/infra/submodules/tools/overview]] |
| §3 并发与共享引用 | [[repos/infra/submodules/MCP 工具集成/state-transition]]、[[repos/infra/submodules/MCP 工具集成/data-models]] |
| §4 规格（启动串行/缓存常驻） | [[repos/infra/submodules/MCP 工具集成/overview]]、[[repos/infra/architecture]] |
| §6 安全（审批缺口/越权静默） | [[repos/infra/submodules/tools/constrains]]、[[repos/infra/constraints]]（待创建，由 supplements stage 生成） |
| §7 版本限定 | [[repos/infra/api-depend]]（待创建，由 supplements stage 生成） |
