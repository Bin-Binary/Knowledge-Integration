---
title: 运行时治理与持久化
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/submodules/契约与协议层
  - Langgraph/submodules/配置与预算治理
  - Langgraph/submodules/基础设施适配层
---

# Langgraph / 运行时治理与持久化 子模块概览

> 本子模块是 Langgraph 仓的**「进程生命周期治理面」**，由四个互不耦合的横切子系统拼成：`infra/checkpoint`（检查点后端注册与存取）、`infra/maintenance`（会话目录 TTL 回收 + 定时调度）、`infra/observability`（指标插件 + 结构化日志切面）、`infra/cybernetics`（控制论风险画像 + 维度剪切管线）。
> 四者的共同点是**「不在业务流程里，但每个流程都绕不开」**：任何一次图执行都要有 checkpointer 兜住 `interrupt()` 挂起，任何一次会话结束都要靠 GC 释放磁盘，任何一次跨层调用都可以挂 `@log_execution`，任何一次接力的交接都要过控制论的风险画像判定。

## 模块定义

负责 **「一次进程/一次会话在被执行完之后，其运行期状态如何被保存、评估、衰减与清理」**：以 `infra/checkpoint/registry.py:CheckpointBackendRegistry` 提供按 `kind` 装配的检查点后端（memory / sqlite，经 `open_for(config)` 依赖倒置注入）；以 `infra/maintenance/session_gc.py:SessionGc` + `scheduler.py:GcScheduler` 提供按 `risk_profile` 分档 TTL 的会话目录回收与 cron 定时；以 `infra/observability/core.py` 提供 `MetricRegistry` / `SinkRegistry` 的两级插件注册与 `EvaluationObservation` 领域无关观测模型，配合 `legacy_context.py:log_execution` 提供跨层日志切面；以 `infra/cybernetics/pipeline.py` 的 `governed_by → dimension_stripping_phase → baseline_reinjection_phase` 三段管线提供「过程→事件→新过程」的风险画像与印记传递。

## 子模块上下文

所属仓与兄弟子模块见 [[repos/Langgraph/overview]]。

```mermaid
graph TD
    Parent["Langgraph 仓"] --> Self["本子模块：运行时治理与持久化"]
    Self -->|CheckpointConfigProtocol / opener_params 依赖倒置| CONTRACTS["兄弟子模块：契约与协议层"]
    Self -->|risk_profile 档位与 TTL / GC 预算数值同源| CFG["兄弟子模块：配置与预算治理"]
    Self -->|param_binding.bind_kwargs 参数按签名裁剪| INFRA["兄弟子模块：基础设施适配层"]
    GW["兄弟子模块：装配与接入网关"] -->|lifespan 打开/关闭 checkpointer 与启动 GcScheduler| Self
    KERNEL["兄弟子模块：图编排内核"] -->|@log_execution 装饰节点| Self
    DOMAIN["兄弟子模块：领域能力组件"] -->|dispatcher 写检查点、反思卡落盘、budget 卡 mining| Self
```

- [[repos/Langgraph/submodules/契约与协议层/overview]]：`CheckpointConfigProtocol`、`QualityEvaluatorProtocol`、`CyberneticHook` 等契约的来源层；`infra/observability/core.py` 直接 import `protocols.evaluation.QualityEvaluatorProtocol`（跨层依赖证据）。
- [[repos/Langgraph/submodules/配置与预算治理/overview]]：`control_risk_profile` 与 `config/budget_policy.json` 的 `risk_profile` 档位**同键**；GC 的 `ttl_by_risk_profile` 与 DAG 检查点 TTL 来自该层。
- [[repos/Langgraph/submodules/基础设施适配层/overview]]：`infra/param_binding.bind_kwargs` 被检查点注册表用来按 opener 签名裁剪多余参数。
- [[repos/Langgraph/submodules/装配与接入网关/overview]]：`api/server.py:lifespan()` 是检查点连接与 `GcScheduler` 的唯一起停点；`app/assembly` 阶段向容器注入 `CheckpointConfigProtocol` 实现。
- [[repos/Langgraph/submodules/图编排内核/overview]]：主控图节点用 `@log_execution` 装饰；`route_approval` 的 `interrupt()` 挂起依赖 checkpointer 才能续跑（见 [[repos/Langgraph/submodules/图中间件管线/overview]]）。
- [[repos/Langgraph/submodules/领域能力组件/overview]]：`DagTaskDispatcher` 写/读 DAG 检查点（`dag_checkpoint:step_N` topic），`components/reflection` 的 budget 卡落盘与 wiki 卡扫描是本层 GC 与会话元数据的真实生产者。

## 模块职责与组织

```mermaid
graph TD
    REG["检查点后端注册单元 registry：register(kind) 装饰器 + registered_kinds + open(按签名裁剪) + open_for(唯一装配入口)"] --> BE["检查点后端实现单元 backends：memory(MemorySaver) / sqlite(AsyncSqliteSaver.from_conn_string)"]
    REG --> DEF["延迟绑定单元 deferred：DeferredCheckpointSaver 代理"]
    BE --> LIFESPAN(("装配与接入网关：api/server.py lifespan"))
    GC["会话回收单元 session_gc：SessionGc.run() 目录级 TTL 回收 + GcReport + SessionArchiveRecorder"] --> SCH["定时调度单元 scheduler：GcScheduler(cron=HH:MM) + MaintenanceTask 线程池执行"]
    SCH --> LIFESPAN
    GC --> ARCH["归档实现：JsonlArchiveRecorder（threading.Lock 串行化）"]
    OBS["观测插件单元 core：MetricRegistry / SinkRegistry / _BasePluginRegistry + EvaluationObservation"] --> MET["指标实现 metrics：ShannonEntropyMetric"]
    OBS --> SNK["汇出实现 sinks：HtmlChartObservationSink"]
    OBS --> QE["质量评估实现 quality_evaluator：TwoStageQualityEvaluator"]
    LOG["日志切面单元 legacy_context：log_execution + SessionRoutingFileHandler + ContextAndSanitizeFilter"] --> ALL(("全仓节点与中间件"))
    CYB["控制论风险画像单元 protocol/activity：ControlRiskProfile / CulminationTrigger / BaseGovernorActivity / 阈值与 TTL"] --> PIPE["控制论三段管线单元 pipeline：governed_by → dimension_stripping_phase → baseline_reinjection_phase"]
    PIPE --> HOOK["钩子单元 hooks：CyberneticHookRegistry / stripping / baseline"]
    PIPE --> JOIN(("领域能力组件：接力/熔断交接点"))
```

| 单元 | 源码 | 承担的职责 |
|---|---|---|
| 检查点后端注册单元 | `infra/checkpoint/registry.py`（64 行） | `@classmethod register(kind)` 装饰器注册后端；`registered_kinds()` 返回**排序后**的 kind 列表；`open(kind, **params)` 经 `infra.param_binding.bind_kwargs(opener, params)` 按 opener 签名**自动裁掉多余参数**，kind 未注册抛 `KeyError`；`open_for(config: CheckpointConfigProtocol)` 是本层对装配层的**唯一入口**（依赖倒置：本层不认识任何具体配置模型） |
| 检查点后端实现单元 | `infra/checkpoint/backends.py`（40 行） | `@register("memory")` → `MemorySaver()`（纯内存，进程重启即丢）；`@register("sqlite")` → `AsyncSqliteSaver.from_conn_string(sqlite_path)`，打开前 `db_path.parent.mkdir(parents=True, exist_ok=True)` |
| 延迟绑定单元 | `infra/checkpoint/deferred.py:DeferredCheckpointSaver` | 延迟绑定 saver 的代理（由 `__init__` 导出确认存在；实现体本轮未逐一核对，`confidence: medium`）。用于打断「图编译期需要 saver / saver 只能在 lifespan 打开」的循环依赖 |
| 会话回收单元 | `infra/maintenance/session_gc.py`（249 行） | 以**目录为回收单元**按 `risk_profile` 分档 TTL 清理会话运行期数据；`run() -> GcReport`（`session_gc.py:160`）；DAG 检查点卡片按 `dag_checkpoint_step` 档**单独过期**；归档指标经 `SessionArchiveRecorder` 依赖倒置注入；**归档失败即跳过删除** |
| 定时调度单元 | `infra/maintenance/scheduler.py`（68 行） | `GcScheduler(task, cron="HH:MM", name="maintenance")`；`next_run_at(now)` 算当日 HH:MM，`<= now` 则 `+timedelta(days=1)`；`start()` 用 `asyncio.create_task` 起 `_loop`；`_loop()` 用 `asyncio.wait_for(self._stop.wait(), timeout=wait_seconds)` 可中断等待，`await asyncio.to_thread(self._task_obj.run)` 把同步 `MaintenanceTask.run()` 丢线程池；异常只 `logger.warning` 不抛出；**不引入外部调度库** |
| 观测插件单元 | `infra/observability/core.py`（227 行） | `EvaluationObservation`（领域无关观测模型）、`VisualizableProtocol`（遵守 ISP，独立于 `QualityEvaluatorProtocol`）、`MetricCalculatorProtocol` / `ObservationSinkProtocol`（DIP 抽象）、`_BasePluginRegistry`（`register` 装饰器 / `discover` 包扫描 / `create` 按 `inspect.signature(__init__)` 过滤 kwargs）、`MetricRegistry`（`_default_package="infra.observability.metrics"`，附加 `create_many`）、`SinkRegistry`（`_default_package="infra.observability.sinks"`，附加 `create_scoped(name="html_chart", scope_key=None)` + `_shared_instances`）、`EvaluationObservabilityDecorator` |
| 日志切面单元 | `infra/observability/legacy_context.py` | `log_execution(operation_name=None, level=logging.INFO)`（`legacy_context.py:252`）——全仓节点/中间件/子模块函数的统一装饰器切面；`SessionRoutingFileHandler(logging.Handler)` 按会话把日志分流到各自文件；`ContextAndSanitizeFilter(logging.Filter)` 上下文注入与脱敏 |
| 指标 / 汇出实现 | `infra/observability/metrics/shannon_entropy.py:ShannonEntropyMetric`、`infra/observability/sinks/html_chart_sink.py:HtmlChartObservationSink` | `MetricCalculatorProtocol` 与 `ObservationSinkProtocol` 的两个默认实现（**唯一**默认指标与汇出器，说明该插件骨架当前是「可扩展但尚未铺开」状态） |
| 质量评估实现 | `infra/quality_evaluator.py:TwoStageQualityEvaluator`（`quality_evaluator.py:23`，`QualityEvaluatorProtocol[ItemT], Generic[ItemT]`） | 两阶段质量评估实现，与 `EvaluationObservabilityDecorator` 组成「先算指标 → 再出可视图」的评估链 |
| 控制论风险画像单元 | `infra/cybernetics/{protocol,activity,models,snapshot}.py` | `ControlRiskProfile`（三档衰减）/ `CulminationTrigger`（三动因）/ `OperationalMotive` 等枚举与 Protocol；`resolve_risk_profile_name()`、`DEFAULT_RISK_THRESHOLDS`、`DEFAULT_BASELINE_TTL_SECONDS`、`BASELINE_TTL_SECONDS`、`BaseGovernorActivity`；`models.py` 的 `CognitiveProcessSnapshot`（`[# Process]`）与 `ReducedEventSnapshot`（`[# Event]`，**纯字符串态**） |
| 控制论管线单元 | `infra/cybernetics/pipeline.py` + `hooks/{registry,stripping,baseline}.py` | 三段：`governed_by`（装饰器挂载治理）→ `dimension_stripping_phase`（过程→事件，维度剪切）→ `baseline_reinjection_phase`（事件→新过程，基线重注入）；`hooks/` 提供 `CyberneticCallContext` / `CyberneticHook` / `CyberneticHookRegistry` 及 stripping / baseline 两侧钩子实现（钩子文件实现体未逐一核对，`confidence: medium`） |

## 名词解释

术语全文见 [[repos/Langgraph/glossary]]，此处只列本子模块特有者。

- **Checkpointer（检查点后端）**：`langgraph` 的 `BaseCheckpointSaver` 实现。本仓以 `kind` 字符串（`"memory"` / `"sqlite"`）注册，装配方**不得**直接 new 具体 saver。
- **`opener`**：`CheckpointerOpener = Callable[..., AbstractAsyncContextManager[BaseCheckpointSaver[Any]]]`——一个**异步上下文管理器工厂**，检查点连接随 `async with` 打开与关闭。
- **依赖倒置的配置协议**：`CheckpointConfigProtocol.opener_params() -> Mapping`；配置方交出一个**候选参数袋**，注册表用 `bind_kwargs` 按 opener 签名裁剪后才真正调用。
- **会话目录（session dir）**：`runtime_memory/{session_id}/` 形态的运行期数据目录，是 GC 的**唯一回收单元**。
- **`risk_profile`（风险画像）**：`IMMUNE_OR_STATIC`（静态长效）/ `PARAMETRIC_DYNAMIC`（阶段中效，默认）/ `HIGHLY_COMPRESSED`（高易变瞬态）；同时决定基线 TTL 与 GC TTL 档位。
- **`CulminationTrigger`（固化动因）**：`TARGET_ACHIEVED`（达成目标）/ `TEMPORAL_TIMEOUT`（轮次耗时止损）/ `ENTROPIC_FRICTION`（信息过载或死循环熔断）。后两者触发接力信号。
- **维度剪切（dimension stripping）**：把过程中噪声信息丢掉、只留下结构化静态印记（`imprint_legacy`）的降维动作，即「过程 → 事件」。
- **基线重注入（baseline reinjection）**：开启新过程前校验前置事件时效、剔除过期反噬分支并注入鲜活印记，即「事件 → 新过程」。
- **归档先于删除（archive-before-delete）**：GC 必须先把 `GcReport` 摘要交给 `SessionArchiveRecorder` 落盘成功，才允许删目录。

## 职责边界

**负责:**

- 检查点后端的注册、参数裁剪与生命周期（`open_for` / `open` / `async with`）（`confidence: high`）。
- 会话运行期目录的 TTL 判定、归档与删除（`SessionGc`），以及按 cron 周期触发的调度（`GcScheduler`）（`confidence: high`）。
- 领域无关的观测模型与两级插件注册（指标 / 汇出器），以及全仓 `@log_execution` 日志切面（`confidence: high`）。
- 控制论风险画像的取值、阈值与 TTL 判定，以及三段治理管线的编排（`confidence: medium`）。

**不负责:**

- 什么数据该落进检查点（由 [[repos/Langgraph/submodules/图编排内核/overview]] 的 `MasterAgentState` 与 [[repos/Langgraph/submodules/领域能力组件/overview]] 的 dispatcher 决定，`confidence: high`）。
- 会话数据的**内容语义**（会话工作记忆、L3 偏好的读写由领域能力组件的记忆引擎负责，`confidence: high`）。
- 预算数值本身的计算与四层回退（由 [[repos/Langgraph/submodules/配置与预算治理/overview]] 的 `BudgetResolver` 负责；本层只**消费**档位与 TTL 数值，`confidence: high`）。
- 具体指标算法与图表渲染细节（由 `MetricCalculatorProtocol` / `ObservationSinkProtocol` 的实现方负责，本层只做注册与调度，`confidence: high`）。
- 熔断后的业务续作决策（由 [[repos/Langgraph/submodules/领域能力组件/overview]] 的接力/重规划逻辑负责，本层只提供事件快照，`confidence: medium`）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langgraph.checkpoint.base`、`langgraph.checkpoint.memory`、`langgraph.checkpoint.sqlite.aio` | `BaseCheckpointSaver`、`MemorySaver`、`AsyncSqliteSaver.from_conn_string` | [[repos/Langgraph/api-depend]] |
| [[repos/Langgraph/submodules/契约与协议层/overview]] | `CheckpointConfigProtocol`、`QualityEvaluatorProtocol`、控制论 Protocol 族 | [[repos/Langgraph/api-depend]] |
| [[repos/Langgraph/submodules/基础设施适配层/overview]] | `infra/param_binding.py:bind_kwargs` | [[repos/Langgraph/submodules/基础设施适配层/api-both]] |
| [[repos/Langgraph/submodules/配置与预算治理/overview]] | `risk_profile` 档位、GC TTL、DAG 检查点 TTL 数值 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| [[repos/Langgraph/submodules/装配与接入网关/overview]] | `lifespan` 起停、`_build_graph_middlewares` 传入的装配参数 | [[repos/Langgraph/submodules/装配与接入网关/api-both]] |
| 第三方 | `PyYAML`（`session_gc.py:_read_frontmatter` 用 `yaml.safe_load`）、`pkgutil`（插件包扫描）、`asyncio`/`threading` | [[repos/Langgraph/resource-analysis]] |

> 插件注册器（`MetricRegistry` / `SinkRegistry`）的 `discover()` 依赖 `pkgutil.iter_modules` 扫描默认包，因此**新增指标/汇出器只需丢文件进 `metrics/` 或 `sinks/` 目录**，不需要改装配层。

## 相关流程

- 流程候选总清单：[[repos/Langgraph/candidate-flow]]
- 候选流 12「运行期数据治理与遥测」：`api/server.py:lifespan()` → `infra/maintenance/session_gc.py:build_session_gc()` / `scheduler.py:GcScheduler` —— **本子模块的主流程载体**
- 候选流 9「检查点断点恢复与续跑」：`DeferredCheckpointSaver` 与 `open_for()` 提供了恢复的物质基础，读取侧在领域能力组件的 dispatcher
- 候选流 1「服务进程启动与双图装配」：`lifespan` 打开/关闭检查点连接并起 `GcScheduler`
- 候选流 4「图级洋葱中间件管线」：`route_approval` 的 `interrupt()` 挂起必须由 checkpointer 兜住才能续跑

> 上述流程的深挖页在 deep-dive 阶段落盘后回填此处链接。

配套成员页：[[repos/Langgraph/submodules/运行时治理与持久化/api-both]]、[[repos/Langgraph/submodules/运行时治理与持久化/feature-coupling]]、[[repos/Langgraph/submodules/运行时治理与持久化/state-transition]]、[[repos/Langgraph/submodules/运行时治理与持久化/constrains]]、[[repos/Langgraph/submodules/运行时治理与持久化/data-models]]。

相关页面：[[repos/Langgraph/architecture]] · [[repos/Langgraph/constraints]] · [[repos/Langgraph/resource-analysis]] · [[repos/Langgraph/specifications]]
