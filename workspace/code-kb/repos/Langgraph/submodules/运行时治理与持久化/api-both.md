---
title: 运行时治理与持久化 对外接口
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - infra/checkpoint/registry.py:CheckpointBackendRegistry
  - infra/checkpoint/registry.py:CheckpointBackendRegistry.open_for()
  - infra/checkpoint/backends.py:open_memory_backend
  - infra/checkpoint/backends.py:open_sqlite_backend
  - infra/checkpoint/deferred.py:DeferredCheckpointSaver
  - infra/maintenance/session_gc.py:SessionGc
  - infra/maintenance/session_gc.py:SessionGc.run()
  - infra/maintenance/session_gc.py:GcReport
  - infra/maintenance/session_gc.py:SessionArchiveRecorder
  - infra/maintenance/session_gc.py:JsonlArchiveRecorder
  - infra/maintenance/scheduler.py:GcScheduler
  - infra/maintenance/scheduler.py:MaintenanceTask
  - infra/observability/core.py:EvaluationObservation
  - infra/observability/core.py:MetricRegistry
  - infra/observability/core.py:SinkRegistry
  - infra/observability/core.py:EvaluationObservabilityDecorator
  - infra/observability/legacy_context.py:log_execution()
  - infra/observability/legacy_context.py:SessionRoutingFileHandler
  - infra/quality_evaluator.py:TwoStageQualityEvaluator
  - infra/cybernetics/pipeline.py:governed_by
  - infra/cybernetics/pipeline.py:dimension_stripping_phase
  - infra/cybernetics/pipeline.py:baseline_reinjection_phase
  - infra/cybernetics/activity.py:resolve_risk_profile_name
confidence: high
status: active
---

# 接口：运行时治理与持久化

> 本子模块的接口面**分四簇，互不依赖**：检查点（注册表 + opener）、回收（GC 任务 + 调度器）、观测（注册器 + 装饰器 + 日志切面）、控制论（三段管线函数 + 钩子注册表）。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `CheckpointBackendRegistry.open_for()` | `@classmethod open_for(config: CheckpointConfigProtocol) -> AsyncContextManager[BaseCheckpointSaver[Any]]` | **装配层唯一入口**：从配置协议取 `kind` 与 `opener_params()`，转调 `open()` | 任何实现 `CheckpointConfigProtocol` 的配置对象 | 异步上下文管理器（yield 出 saver） | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `CheckpointBackendRegistry.open()` | `@classmethod open(kind: str, **params)` | 查表取 opener，经 `infra.param_binding.bind_kwargs(opener, params)` 按 opener 签名裁剪后调用 | `kind` + 候选参数袋 | 同上；`kind` 未注册抛 `KeyError` | [[repos/Langgraph/submodules/基础设施适配层/api-both]] |
| `CheckpointBackendRegistry.register()` | `@classmethod register(kind: str)` 类装饰器 | 注册一个 opener；`registered_kinds()` 返回**排序**后的已注册 kind 列表 | opener 可调用对象 | 原样返回被装饰对象 | — |
| `open_memory_backend()` / `open_sqlite_backend()` | async contextmanager：`open_memory_backend()` / `open_sqlite_backend(sqlite_path)` | 两个内置 opener：`MemorySaver()`；`AsyncSqliteSaver.from_conn_string(sqlite_path)` 并 `db_path.parent.mkdir(parents=True, exist_ok=True)` | sqlite 版需 `sqlite_path` | `async with` 内产出 saver，出块即关闭连接 | [[repos/Langgraph/submodules/运行时治理与持久化/constrains]] |
| `DeferredCheckpointSaver` | `BaseCheckpointSaver[Any]` 代理 | 延迟绑定真实 saver，解「图编译期需 saver / 连接只在 lifespan 打开」的时序冲突 | — | 满足 `BaseCheckpointSaver` 接口 | `confidence: medium`（实现体未逐一核对） |
| `SessionGc.run()` | `run(self) -> GcReport`（`session_gc.py:160`，满足 `MaintenanceTask` Protocol） | 扫描会话目录 → 按 `risk_profile` TTL 判定 → 归档 → 删除并统计 | 无（构造期注入 `runtime_root` / `ttl_by_risk_profile` / `recorder`） | `GcReport` | [[repos/Langgraph/submodules/运行时治理与持久化/data-models]] |
| `SessionGc(...)` | `SessionGc(runtime_root, ttl_by_risk_profile: Mapping[str, int], *, recorder=None, default_risk_profile="PARAMETRIC_DYNAMIC", dag_ttl_key, dag_topic_prefix, now_fn=time.time)` | 回收器构造；`now_fn` 可注入是为**单测确定性** | 见左 | 实例 | — |
| `SessionArchiveRecorder.record()` | Protocol：`record(summary: Mapping) -> None` | 归档指标的依赖倒置出口；默认实现 `JsonlArchiveRecorder`（`threading.Lock` 保证多线程写入不交错） | 归档摘要映射 | 无 | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `GcScheduler(...)` / `start()` / `stop()` / `next_run_at()` | `GcScheduler(task: MaintenanceTask, cron="HH:MM", *, name="maintenance")`；`next_run_at(now) -> datetime` | 每日常驻定时；`start()` 起 asyncio 任务，`stop()` set `_stop` Event + cancel 并吞 `CancelledError` | `MaintenanceTask` 实例 + cron 串 | `next_run_at` 返回下次执行时刻（当日 HH:MM，`<= now` 则顺延一天） | — |
| `MaintenanceTask` | Protocol：`run() -> Any`（**同步**方法） | 调度器侧契约：由 `asyncio.to_thread` 丢线程池执行，避免阻塞事件循环 | — | 任意结果（`SessionGc` 返回 `GcReport`） | — |
| `EvaluationObservation` | `@dataclass(frozen=True)`：`timestamp, domain, item_id, quality_score, metrics: Dict[str, float]` | 领域无关观测模型，支持任意多维指标**动态挂载** | — | — | [[repos/Langgraph/submodules/运行时治理与持久化/data-models]] |
| `MetricRegistry` / `SinkRegistry` | 继承 `_BasePluginRegistry`：`register(name)` 装饰器、`discover(package_name)`、`create(name, **kwargs)`；`MetricRegistry.create_many(names=None, kwargs_map=None)`；`SinkRegistry.create_scoped(name="html_chart", *, scope_key=None, **kwargs)` | 指标与汇出器的**插件注册表**；`create` 按 `inspect.signature(plugin_cls.__init__)` 过滤 kwargs；`create_scoped` 借助 `_shared_instances` 做作用域内实例复用 | 插件名 + kwargs | 插件实例；未命中抛 `LookupError` | — |
| `log_execution()` | `log_execution(operation_name: Optional[str] = None, level: int = logging.INFO)`（`legacy_context.py:252`） | 全仓函数级日志切面装饰器工厂 | 操作名与日志级别 | 装饰器 | — |
| `SessionRoutingFileHandler` / `ContextAndSanitizeFilter` | `logging.Handler` / `logging.Filter` | 按会话把日志分流到各自文件；上下文注入 + 脱敏 | 标准 logging 入参 | 标准 logging 语义 | [[repos/Langgraph/human-interfaces]] |
| `TwoStageQualityEvaluator` | `class TwoStageQualityEvaluator(QualityEvaluatorProtocol[ItemT], Generic[ItemT])`（`quality_evaluator.py:23`） | 两阶段质量评估实现 | 泛型 `ItemT` | 满足 `QualityEvaluatorProtocol` | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `EvaluationObservabilityDecorator` | 装饰器类 | 把质量评估结果转成 `EvaluationObservation` 并经 `ObservationSinkProtocol.record()` 落盘、`render()` 出图 | 评估器 + 指标计算器 + 汇出器 | 可视图路径（`str`） | — |
| `governed_by` / `dimension_stripping_phase` / `baseline_reinjection_phase` | 三段管线函数（`infra/cybernetics/pipeline.py`） | 「装饰治理 → 过程转事件（维度剪切）→ 事件重注入新过程」 | 过程快照 / 事件快照 | `ReducedEventSnapshot` / 新过程上下文 | [[repos/Langgraph/submodules/运行时治理与持久化/data-models]] |
| `resolve_risk_profile_name()` | `resolve_risk_profile_name(...)`（`activity.py`） | 归一化风险画像名；配套 `DEFAULT_RISK_THRESHOLDS`、`DEFAULT_BASELINE_TTL_SECONDS`、`BASELINE_TTL_SECONDS` | 画像名或枚举 | 字符串档位名 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |

> **线程/重入约束**：`GcScheduler._loop()` 通过 `asyncio.to_thread` 执行同步 `run()`，因此 `SessionGc` 必须**线程安全**；默认 `JsonlArchiveRecorder` 用 `threading.Lock` 串行化写入即为此。检查点连接**不**允许每请求新建（见 [[repos/Langgraph/submodules/运行时治理与持久化/constrains]] R1）。
> `infra/cybernetics/models.py` 文件头明文约束：**严禁依赖 LangChain，仅依赖标准库 + protocol**。

## 调用方

**本仓调用方:**

- [[repos/Langgraph/submodules/装配与接入网关/overview]]：`api/server.py:lifespan()` 是检查点连接与 `GcScheduler` 的唯一起停点（候选流 1 / 流 12）；`app/container.py:_build_graph_middlewares()` 与本子模块的检查点装配存在参数传递（⚠️ 见 [[repos/Langgraph/submodules/装配与接入网关/constrains]] 的高危缺陷登记）。
- [[repos/Langgraph/submodules/图编排内核/overview]]：主控图与节点函数统一被 `@log_execution` 装饰。
- [[repos/Langgraph/submodules/图中间件管线/overview]]：四个中间件（`context_guard` / `knowledge_rag` / `route_approval` / `memory_commit`）均挂 `@log_execution`；`route_approval` 的 `interrupt()` 挂起依赖 checkpointer 才能续跑。
- [[repos/Langgraph/submodules/领域能力组件/overview]]：`components/planning/dispatcher.py` 写读 DAG 检查点；`components/internal_knowledge/memory/retention_gc.py` 是**同名的另一套 GC**（会话级记忆淘汰），与本层的目录级 GC 职责相邻但实现独立；`components/reflection` 的预算卡 mining 产物是 wiki 卡来源之一。

**跨仓调用方:** 无。观测与治理接口均不经 HTTP 暴露；运维侧观测查询走 [[repos/Langgraph/api-surface]] 的 `/v1/ops/observability/{inspect,report}`。
