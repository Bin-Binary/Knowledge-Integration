---
title: 运行时治理与持久化 约束与风险
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - infra/checkpoint/registry.py:CheckpointBackendRegistry
  - infra/checkpoint/backends.py:open_sqlite_backend
  - infra/checkpoint/backends.py:open_memory_backend
  - infra/maintenance/session_gc.py:SessionGc
  - infra/maintenance/scheduler.py:GcScheduler
  - infra/observability/core.py:_BasePluginRegistry
  - infra/observability/core.py:SinkRegistry.create_scoped()
  - infra/cybernetics/models.py:CognitiveProcessSnapshot
confidence: high
status: active
---

# 约束与风险：运行时治理与持久化

> 本层的约束几乎全部是**「静默失败」型**：参数被裁剪不报错、定时任务异常只 warning、frontmatter 不合法就跳过。这类约束不会在测试里爆出来，只会在生产里安静地失效。

## 硬约束（源码明文 / 明确实现）

| 编号 | 约束 | 依据 | 违反后果 | 置信度 |
|---|---|---|---|---|
| **R1** | **禁止每个请求都新建 sqlite 检查点连接**：连接随 `lifespan` 打开与关闭 | `infra/checkpoint/backends.py` docstring 明文 | 连接风暴、SQLite 锁竞争、句柄泄漏 | high |
| **R2** | **归档失败即跳过删除**，绝不「先删后记」 | `session_gc.py` 模块 docstring 四要点之一 | 删除不可逆 + 审计链断裂 | high |
| **R3** | **检查点 opener 参数按签名自动裁剪**：`open(kind, **params)` 经 `bind_kwargs(opener, params)` | `registry.py` | 配置键拼错**不报错**，参数被静默丢弃后走 opener 默认值 | high |
| **R4** | `kind` 未注册时 `open()` 抛 `KeyError` | `registry.py` | 启动期即失败（这是好事，属显式失败） | high |
| **R5** | `SessionGc._read_frontmatter()` **只解析 frontmatter**（首行 `---` 分隔，`yaml.safe_load`），正文不载入内存 | `session_gc.py` | 卡片 frontmatter 非法 yaml → 元数据读不出 → TTL 只能走默认档 | high |
| **R6** | `GcScheduler._loop()` 捕获异常后**只 `logger.warning`，不抛出** | `scheduler.py` | GC 失败是**静默**的，无告警指标（见风险 K3） | high |
| **R7** | 调度器**不引入外部调度库**，与启动扫描共用同一任务实例 | `scheduler.py` docstring | 无法用 cron 表达式做多任务编排，只能每日单点 | high |
| **R8** | `MaintenanceTask.run()` 必须是**同步**方法 | `scheduler.py` Protocol 定义 | 写成协程则 `asyncio.to_thread` 不执行实际工作 | high |
| **R9** | `infra/cybernetics/models.py` **严禁依赖 LangChain**，仅标准库 + protocol | `models.py` docstring | 破坏控制论层可移植性（该层设计为「可整体摘出」） | high |
| **R10** | 插件 `create(name, **kwargs)` 按 `inspect.signature(plugin_cls.__init__)` 过滤；未命中抛 `LookupError` | `observability/core.py:_BasePluginRegistry` | 未知插件名显式失败；多余 kwargs 静默丢弃 | high |
| **R11** | `discover()` 跳过 `_` 开头的模块 | `observability/core.py` | 以 `_` 前缀命名的指标/汇出器**不会被发现** | high |
| **R12** | `memory` 检查点后端 = `MemorySaver()`，**进程重启即丢** | `backends.py` docstring | 只能用于调试与单测；用它跑人工审批会丢失挂起点 | high |
| **R13** | `ReducedEventSnapshot` 为**纯字符串态**事件 | `models.py` | 塞入活对象会破坏跨进程/跨会话接力 | high |
| **R14** | `_resolve_ttl(profile)` 未命中时回退到 `default_risk_profile="PARAMETRIC_DYNAMIC"` | `session_gc.py` | 档位名拼错 → 静默使用默认 TTL，可能误删或漏删 | high |

## 风险登记

| 编号 | 风险 | 触发条件 | 影响 | 缓解 | 置信度 |
|---|---|---|---|---|---|
| **K1** | 静默参数丢弃 | 配置键拼写错误（`sqlite_path` 写成 `sqlite_db`） | opener 走默认值或直接 `TypeError`；若 opener 有默认值则**行为静默改变** | 在 `CheckpointConfigProtocol.opener_params()` 侧做键白名单断言 | medium |
| **K2** | `risk_profile` 四处命名漂移 | 改枚举 / 改 json / 改 GC 表但漏一处 | 档位回落默认，TTL 与阈值错配 | 见 [[repos/Langgraph/submodules/运行时治理与持久化/feature-coupling]] 第 6 条 | medium |
| **K3** | GC 失败不可观测 | `run()` 抛异常 | 仅一条 warning 日志 → 磁盘只增不减 | 建议把 `GcReport` 经 `SessionArchiveRecorder` 一并落盘并由运维接口巡检 | medium |
| **K4** | 同名 GC 误用 | 把 `components/internal_knowledge/memory/retention_gc.py` 与 `infra/maintenance/session_gc.py` 混为一谈 | 误删整目录 | 命名上标清「会话目录级 / 会话记忆条目级」 | high |
| **K5** | `SinkRegistry._shared_instances` 跨作用域污染 | `create_scoped(scope_key=None)` 时落到共享实例 | 多会话共用同一汇出器，图表数据串联 | 调用方必须显式给 `scope_key`（`_shared_instances` 的完整清理逻辑本轮未读完，`confidence: medium`） | medium |
| **K6** | sqlite 连接与 `lifespan` 强绑 | 单测未走 lifespan 直接构造图 | 检查点后端未打开，`interrupt()` 恢复失败 | 装配与接入网关层统一用 `DeferredCheckpointSaver` 代理 | medium |
| **K7** | 控制论钩子实现体未核 | `hooks/stripping.py` / `hooks/baseline.py` 未逐行读 | 风险阈值与 TTL 的实际衰减判据只能到 `activity.py` 常量层 | deep-dive 阶段应在候选流「接力与熔断」专项补读 | medium |

## 待复核清单（交给后续 deep-dive / lint）

1. `infra/checkpoint/deferred.py:DeferredCheckpointSaver` 的实现体（代理粒度、`aget_tuple` 等是否全量转发）。
2. `infra/maintenance/session_gc.py` 第 120–249 行（`_iter_session_dirs` 之后的删除与归档调用链、`bytes_freed` 统计口径）。
3. `infra/observability/core.py` 第 140–227 行（`create_scoped` 与 `_shared_instances` 的作用域隔离与清理）。
4. `infra/cybernetics/hooks/{stripping,baseline}.py` 与 `pipeline.py` 的实际调用顺序（三段是函数串联还是装饰器叠加）。

相关页面：[[repos/Langgraph/constraints]] · [[repos/Langgraph/submodules/运行时治理与持久化/state-transition]] · [[repos/Langgraph/submodules/运行时治理与持久化/data-models]]
