---
title: 运行时治理与持久化 数据模型
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - infra/maintenance/session_gc.py:GcReport
  - infra/maintenance/session_gc.py:SessionArchiveRecorder
  - infra/maintenance/session_gc.py:JsonlArchiveRecorder
  - infra/observability/core.py:EvaluationObservation
  - infra/cybernetics/models.py:CognitiveProcessSnapshot
  - infra/cybernetics/models.py:ReducedEventSnapshot
  - infra/cybernetics/snapshot.py:ExecutionCostSnapshot
  - infra/checkpoint/registry.py:CheckpointerOpener
confidence: high
status: active
---

# 数据模型：运行时治理与持久化

> 本层的数据模型分三族：**回收族**（`GcReport` + 会话元数据 + DAG 检查点卡片）、**观测族**（`EvaluationObservation` + 插件注册项）、**控制论族**（过程快照 / 事件快照 / 代价快照 + 三个枚举）。

## 一、回收族

### 1.1 `GcReport`（回收结果）

`@dataclass(frozen=True)`，`infra/maintenance/session_gc.py`：

| 字段 | 含义 | 备注 |
|---|---|---|
| `sessions_scanned` | 本轮扫描的会话目录数 | 分母 |
| `sessions_deleted` | 实际删除的会话目录数 | 已被归档成功后才计入 |
| `sessions_skipped` | 跳过删除的会话数 | 含「未过 TTL」与「归档失败」两类 |
| `checkpoints_deleted` | 删除的 DAG 检查点卡片数 | 按 `dag_checkpoint_step` 档单独过期 |
| `bytes_freed` | 释放字节数 | 统计口径（本轮未读 120–249 行，`confidence: medium`） |

> 该对象同时是 `SessionArchiveRecorder.record(summary: Mapping)` 的输入来源，因此**字段名即归档 jsonl 的键**，改名会破坏既有归档数据的可读性。

### 1.2 归档出口（依赖倒置）

| 名称 | 形态 | 说明 |
|---|---|---|
| `SessionArchiveRecorder` | Protocol：`record(summary: Mapping) -> None` | GC 只依赖此协议；装配方可换实现 |
| `JsonlArchiveRecorder` | 默认实现 | jsonl 追加写；用 `threading.Lock` 保证多线程不交错（因 GC 在 `asyncio.to_thread` 中执行） |

### 1.3 会话元数据与目录约定

| 常量 / 文件 | 值 | 作用 |
|---|---|---|
| `SESSION_META_FILENAME` | `"_session_meta.json"` | 会话级元数据文件名，GC 的 TTL 判定依据之一（`_load_meta(session_dir)`） |
| `DAG_TTL_KEY` | `"dag_checkpoint_step"` | meta/frontmatter 中的 TTL 档键 |
| `DAG_TOPIC_PREFIX` | `"dag_checkpoint:step_"` | DAG 检查点卡片的 topic 前缀，`N` 为步号；与 [[repos/Langgraph/submodules/领域能力组件/overview]] 的 dispatcher 写入侧**必须一致** |
| 会话目录 | `runtime_memory/{session_id}/` | 回收的**最小单元**（整目录） |

### 1.4 检查点侧类型

| 名称 | 定义 | 说明 |
|---|---|---|
| `CheckpointerOpener` | `Callable[..., AbstractAsyncContextManager[BaseCheckpointSaver[Any]]]` | opener 类型别名；参数由 `bind_kwargs` 按签名裁剪 |
| `CheckpointConfigProtocol` | `kind` + `opener_params() -> Mapping` | 由配置层实现（见 [[repos/Langgraph/submodules/配置与预算治理/overview]]） |
| 已注册 kind | `memory`（`MemorySaver`）、`sqlite`（`AsyncSqliteSaver.from_conn_string(sqlite_path)`） | `registered_kinds()` **排序**返回 |

## 二、观测族

### 2.1 `EvaluationObservation`

`@dataclass(frozen=True)`，`infra/observability/core.py`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `timestamp` | 时间戳 | 观测时刻 |
| `domain` | `str` | 领域标识（**领域无关设计**：同一模型服务多个领域） |
| `item_id` | 标识 | 被测条目 |
| `quality_score` | 数值 | 质量分 |
| `metrics` | `Dict[str, float]` | 任意多维指标**动态挂载**，键即指标名 |

### 2.2 插件三协议

| 名称 | 成员 | 角色 |
|---|---|---|
| `MetricCalculatorProtocol` | `@property name`、`compute(text, raw_item=None) -> Dict[str, float]` | 指标计算（DIP 抽象） |
| `ObservationSinkProtocol` | `record(obs)`、`render(output_path=None) -> str` | 观测汇出 + 出图 |
| `VisualizableProtocol` | `export_visualization(output_path=None) -> str` | 可视化能力，**遵守 ISP**，与 `QualityEvaluatorProtocol` 独立 |

### 2.3 注册表

| 名称 | 默认包 | 特有方法 |
|---|---|---|
| `MetricRegistry` | `infra.observability.metrics` | `create_many(names=None, kwargs_map=None)`（`names=None` 取**全部**已注册） |
| `SinkRegistry` | `infra.observability.sinks` | `create_scoped(name="html_chart", *, scope_key=None, **kwargs)` + `_shared_instances` |

默认实现各一个：`ShannonEntropyMetric`（指标）、`HtmlChartObservationSink`（汇出器）。

## 三、控制论族

### 3.1 三个枚举

| 枚举 | 取值 | 语义 |
|---|---|---|
| `ControlRiskProfile` | `IMMUNE_OR_STATIC` / `PARAMETRIC_DYNAMIC`（默认） / `HIGHLY_COMPRESSED` | 印记时效衰减等级；同时决定基线 TTL 与 GC TTL 档 |
| `CulminationTrigger` | `TARGET_ACHIEVED` / `TEMPORAL_TIMEOUT` / `ENTROPIC_FRICTION` | 过程固化为事件的动因；后两者触发接力信号 |
| `OperationalMotive` | （枚举，取值未逐一核对，`confidence: medium`） | 治理活动动机 |

### 3.2 过程快照（`[# Process]`）

`CognitiveProcessSnapshot`（`models.py`，满足 `TargetProcess`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `worker_name` | `str` | 工作单元名 |
| `summary_payload` | `Dict` | 过程摘要载荷（噪声留在此处，剪切时丢弃） |
| `chronological_gradient_latch_time` | `float = time.time()` | 时间梯度锁存时间 |
| `control_risk_profile` | `ControlRiskProfile = PARAMETRIC_DYNAMIC` | 风险画像 |

### 3.3 事件快照（`[# Event]`，纯字符串态）

`ReducedEventSnapshot`（`models.py`，满足 `ReducedEvent`）：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `terminal_node_culmination` | `float` | — | 固化时刻 |
| `resultant_state` | `str` | — | 结果态（**字符串**，非活对象） |
| `imprint_legacy` | `Dict` | — | 剥离后留存的静态印记（下游接力继承的基线） |
| `trigger` | `CulminationTrigger` | `TARGET_ACHIEVED` | 固化动因 |
| `risk_profile_name` | `str` | `"PARAMETRIC_DYNAMIC"` | 画像**名**而非枚举，便于序列化 |
| `claimed_written_files` | `Tuple[str, ...]` | — | 声明已落盘的文件清单（防重复写/防虚报） |

### 3.4 其它快照与常量

| 名称 | 归属 | 说明 |
|---|---|---|
| `ExecutionCostSnapshot` | `infra/cybernetics/snapshot.py` | 执行代价快照（轮次/耗时口径） |
| `ReducedEventDigest` | `infra/cybernetics`（`__init__` 导出；所在模块未逐一核对，`confidence: medium`） | 事件摘要 |
| `DEFAULT_RISK_THRESHOLDS` / `DEFAULT_BASELINE_TTL_SECONDS` / `BASELINE_TTL_SECONDS` | `activity.py` | 风险阈值表与基线 TTL 常量 |
| `resolve_risk_profile_name()` | `activity.py` | 画像名归一化 |
| `PathologicalFailure` / `ImprintReflectionCounterBite` / `ProcessTyrannyInundation` | `protocol.py` | 病态失败与反噬告警的类型（仅在 `__init__` 导出层确认） |

## 四、跨层数据流转

```mermaid
flowchart LR
    P["CognitiveProcessSnapshot（过程）"] -->|dimension_stripping_phase| E["ReducedEventSnapshot（事件·字符串态）"]
    E -->|imprint_legacy 注入| N["新过程上下文"]
    E -->|risk_profile_name| GC["SessionGc TTL 档位"]
    E -->|trigger=TEMPORAL/ENTROPIC| RELAY["接力信号（领域能力组件）"]
    GC --> R["GcReport"]
    R -->|record(summary)| ARC["JsonlArchiveRecorder"]
    OBS["EvaluationObservation"] -->|record(obs)| SINK["HtmlChartObservationSink"]
```

相关页面：[[repos/Langgraph/data-models]] · [[repos/Langgraph/submodules/运行时治理与持久化/state-transition]] · [[repos/Langgraph/submodules/运行时治理与持久化/constrains]]
