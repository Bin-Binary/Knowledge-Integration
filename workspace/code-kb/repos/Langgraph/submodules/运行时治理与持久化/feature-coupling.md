---
title: 运行时治理与持久化 特性耦合
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - infra/checkpoint/registry.py:CheckpointBackendRegistry.open_for()
  - infra/checkpoint/backends.py:open_sqlite_backend
  - infra/maintenance/session_gc.py:SessionGc
  - infra/maintenance/session_gc.py:JsonlArchiveRecorder
  - infra/maintenance/scheduler.py:GcScheduler
  - infra/observability/core.py:MetricRegistry
  - infra/observability/core.py:SinkRegistry
  - infra/observability/legacy_context.py:log_execution()
  - infra/cybernetics/models.py:ReducedEventSnapshot
  - infra/cybernetics/activity.py:BASELINE_TTL_SECONDS
confidence: medium
status: active
---

# 特性耦合：运行时治理与持久化

> 本子模块是**横切面**，耦合全部发生在「别人调我 / 我读别人的数值」两个方向上，几乎没有**回写**业务状态。因此耦合总特征是：**耦合点少，但每个耦合点都是硬约束**。

## 耦合关系图

```mermaid
flowchart LR
    GW["装配与接入网关 api/server.py lifespan"] -->|直接调用 async with| CP["检查点后端 registry.open_for / backends"]
    GW -->|直接调用 start/stop| SCH["定时调度 scheduler.GcScheduler"]
    SEM["图中间件管线 route_approval interrupt()"] -->|共享状态 检查点线程 thread_id| CP
    DOM["领域能力组件 dispatcher 写 DAG 检查点 dag_checkpoint:step_N"] -->|共享状态 目录布局| GC["会话回收 session_gc.SessionGc"]
    CFG["配置与预算治理 risk_profile / GC TTL"] -->|配置 同键档位| GC
    CFG -->|配置 risk_profile_name 同键| CYB["控制论 activity/protocol"]
    GC -->|协议级耦合 SessionArchiveRecorder| ARC["JsonlArchiveRecorder 归档 jsonl"]
    KERNEL["图编排内核 节点函数"] -->|直接调用 @log_execution| LOG["日志切面 legacy_context"]
    MW["图中间件管线 四个中间件"] -->|直接调用 @log_execution| LOG
    INFRA["基础设施适配层 param_binding.bind_kwargs"] -->|直接调用 按签名裁剪参数| CP
    CYB -->|事件 TaskVerifiedSuccess/接力信号| DOM
    OBS["观测插件 core MetricRegistry/SinkRegistry"] -->|协议级耦合 QualityEvaluatorProtocol| CONTRACT["契约与协议层"]
```

## 耦合的特性

| 特性 | 说明 | 证据 | 置信度 |
|---|---|---|---|
| **检查点 ↔ 人工审批挂起** | `route_approval` 用 `interrupt()` 挂起，能否续跑**完全**取决于 checkpointer 是否持久化并在恢复时按 `thread_id` 找回；改用 `memory` 后端 = 挂起即丢 | `graphs/middlewares/route_approval.py` + `infra/checkpoint/backends.py` | high |
| **会话目录 ↔ DAG 检查点卡片** | GC 以**目录**为回收单元，DAG 检查点卡片必须按 `dag_checkpoint_step` 档**单独过期**，否则「目录整体删」与「单步续跑」互斥 | `session_gc.py` 常量 `DAG_TTL_KEY="dag_checkpoint_step"` / `DAG_TOPIC_PREFIX="dag_checkpoint:step_"` | high |
| **`risk_profile` 双份消费** | 同一档位名同时喂给控制论基线 TTL（`BASELINE_TTL_SECONDS`）与 GC 的 `ttl_by_risk_profile`；档位名写错会两边同时回退到默认档 | `activity.py` + `session_gc.py:_resolve_ttl()` | high |
| **归档先于删除** | `SessionGc` 必须先经 `SessionArchiveRecorder.record()` 成功才允许删目录，**归档失败即跳过**，绝不「先删后记」 | `session_gc.py` 模块 docstring | high |
| **调度器线程化** | 同步 `MaintenanceTask.run()` 被 `asyncio.to_thread` 丢线程池 → 归档实现必须线程安全（`JsonlArchiveRecorder` 用 `threading.Lock`） | `scheduler.py:_loop()` + `session_gc.py` | high |
| **`@log_execution` 全域切面** | 该装饰器被内核节点、四个图中间件、多处领域组件同时使用：**改它会改所有层的日志形态** | `legacy_context.py:252` | high |
| **观测插件按包扫描发现** | `discover(package_name)` 用 `pkgutil.iter_modules` 自动 import 默认包（跳过 `_` 开头模块）→ 新增指标/汇出器**零装配改动**，也意味着**文件名即注册名** | `observability/core.py:_BasePluginRegistry` | high |
| **控制论零 LangChain 依赖** | `models.py` docstring 明文：严禁依赖 LangChain，仅标准库 + protocol。这条是为了让控制论层可被 lib 外移植 | `infra/cybernetics/models.py` | high |
| **纯字符串态事件** | `ReducedEventSnapshot` 是 `[# Event]` 且**纯字符串态**（`risk_profile_name: str`、`trigger: CulminationTrigger`）——刻意不携带活对象，以便跨进程/跨会话接力时序列化 | `models.py` | high |

## 耦合方式

| 耦合对象 | 耦合方式 | 具体点 | 解耦手段 |
|---|---|---|---|
| 装配与接入网关 | 直接调用（生命周期） | `lifespan()` 内 `async with CheckpointBackendRegistry.open_for(cfg)`；`GcScheduler.start()/stop()` | 检查点侧用 `CheckpointConfigProtocol` 依赖倒置，装配层只交配置对象 |
| 基础设施适配层 | 直接调用（工具函数） | `open()` 内 `param_binding.bind_kwargs(opener, params)` | 纯函数，无状态 |
| 配置与预算治理 | 配置（同键数值） | `risk_profile` 档位名、`ttl_by_risk_profile`、DAG 检查点 TTL | 用 `Mapping[str, int]` 传入，本层不读配置文件 |
| 契约与协议层 | 协议级耦合 | `CheckpointConfigProtocol`、`QualityEvaluatorProtocol`、`MetricCalculatorProtocol`、`ObservationSinkProtocol`、`SessionArchiveRecorder` | 全部 Protocol，实现可替换 |
| 图编排内核 / 图中间件管线 | 共享状态 + 装饰器切面 | 检查点 `thread_id`（= session_id）共享；`@log_execution` 装饰节点与中间件 | 内核只认 `MasterAgentState`，不认 saver |
| 领域能力组件 | 共享状态（目录布局）+ 事件 | DAG 检查点 `dag_checkpoint:step_N` 卡片；`TaskVerifiedSuccessEvent` / `CulminationTrigger` | 事件走 `AsyncEventBus`，不做直接方法调用 |
| 观测侧 | 协议级耦合 + 反射 | `inspect.signature(plugin_cls.__init__)` 过滤 kwargs | 插件自发现，装配层不枚举 |

## 解耦边界与注意

1. **不要把 `SessionGc` 当会话级记忆淘汰器**：`components/internal_knowledge/memory/retention_gc.py` 是**会话内记忆条目的淘汰**，本层 `session_gc.py` 是**会话目录的整目录回收**。两者同名不同层，改错对象会误删整目录（`confidence: high`）。
2. **不要绕过 `open_for()` 直接 `open(kind, ...)` 之外的路径构造 saver**：`open()` 会按 opener 签名裁剪参数，绕过它等于绕过唯一的参数校验/对齐点（`confidence: high`）。
3. **不要把 `run()` 改成 async**：`GcScheduler` 契约要求同步 `run()` 并丢线程池；改成协程会让 `asyncio.to_thread` 拿到协程对象而静默不执行（`confidence: medium`）。
4. **不要在 `MetricRegistry`/`SinkRegistry` 默认包里放 `_` 开头的文件当正式插件**：`discover()` 跳过 `_` 开头模块（`confidence: high`）。
5. **不要把业务状态塞进 `ReducedEventSnapshot`**：它是纯字符串态、只承载 `imprint_legacy` 静态印记；活对象会破坏跨进程接力（`confidence: high`）。
6. **`risk_profile` 改名要同步四处**：控制论 `ControlRiskProfile` 枚举、`config/budget_policy.json` 档位键、GC `ttl_by_risk_profile` 表、`resolve_risk_profile_name()` 的归一化分支（`confidence: medium`）。

相关页面：[[repos/Langgraph/submodules/运行时治理与持久化/overview]] · [[repos/Langgraph/submodules/运行时治理与持久化/constrains]] · [[repos/Langgraph/submodules/运行时治理与持久化/state-transition]] · [[repos/Langgraph/constraints]]
