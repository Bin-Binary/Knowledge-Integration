---
title: 可观测性与质量治理
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/core.py:EvaluationObservation
  - sources/infra/observability/core.py:MetricCalculatorProtocol
  - sources/infra/observability/core.py:ObservationSinkProtocol
  - sources/infra/observability/core.py:VisualizableProtocol
  - sources/infra/observability/core.py:_BasePluginRegistry
  - sources/infra/observability/legacy_context.py:_trace_id_var
  - sources/infra/quality_evaluator.py:TwoStageQualityEvaluator
confidence: high
status: active
---

# 数据模型：可观测性与质量治理
> 本子模块只有一处显式数据载体（不可变观测快照 `EvaluationObservation`），其余「模型」体现为协议契约、注册中心类级注册表与 `contextvars` 上下文变量；无状态机流程，故不单独出状态机页。

## 数据载体总览
| 名称 | 形态 | 可变性 | 生命周期 | 证据 |
|---|---|---|---|---|
| `EvaluationObservation` | `@dataclass(frozen=True)` | 不可变 | 单次 `evaluate` 内构造后交给 sink | `core.py:EvaluationObservation` |
| 指标字典 `metrics` | `Dict[str, float]` | 每次新建后合并多个算子输出 | 随观测快照 | `core.py:EvaluationObservabilityDecorator.evaluate()` |
| trace/session 上下文 | 4 个 `contextvars.ContextVar` | 可变（set/reset Token） | 请求/任务级 | `legacy_context.py:_trace_id_var` |
| `MetricRegistry._registry` / `SinkRegistry._registry` | 类级 `Dict[str, Type]` | 注册后只增 | 进程级 | `core.py:_BasePluginRegistry.register()` |
| `SinkRegistry._shared_instances` | 类级 `Dict[str, sink]` | 按 `scope_key` 首创建后复用 | 进程级 | `core.py:SinkRegistry.create_scoped()` |
| 会话日志句柄表 | `OrderedDict[str, file]`（LRU 64） | 可变 | handler 生命周期 | `legacy_context.py:SessionRoutingFileHandler` |
| 质量评估规则表 | 实例级 `Dict[Hashable, HeuristicRuleFn]` | 可追加（`register_rule`） | 评估器实例级 | `quality_evaluator.py:TwoStageQualityEvaluator.__init__()` |

## 关键结构字段
**EvaluationObservation**
| 字段 | 类型 | 说明 | 来源 |
|---|---|---|---|
| `timestamp` | `float` | `time.time()` 采集时刻 | 代码 |
| `domain` | `str` | 观测域标签，默认 `"default"`，用于多评估器区分 | 代码 |
| `item_id` | `str` | 默认按 `info_id`→`message_id`→`doc_id`→`id` 取，兜底 `anon_<id(obj)>` | 代码 |
| `quality_score` | `float` | 内层评分 `round(score,4)` | 代码 |
| `metrics` | `Dict[str, float]` | 多算子结果合并（同名键后者覆盖） | 代码 |

## 实体关系
```mermaid
erDiagram
    EVALUATOR ||--o| DECORATOR : "被透明包裹"
    DECORATOR ||--o{ METRIC_PLUGIN : "create_many 装配"
    DECORATOR ||--|| SINK : "create_scoped 获取"
    DECORATOR ||--o{ OBSERVATION : "每次 evaluate 产生"
    OBSERVATION }o--|| SINK : "record 写入"
    SINK ||--o| SHARED_SINK : "scope_key 复用"
    CONTEXT_VARS ||--o{ LOG_RECORD : "注入 trace_id/session_id"
```

## 协议契约（结构化约束而非实体）
| 协议 | 必须成员 | 用途 | 证据 |
|---|---|---|---|
| `MetricCalculatorProtocol` | `name` 属性；`compute(text, raw_item=None) -> Dict[str, float]` | 指标算子，可按需注入 `raw_item` | `core.py:MetricCalculatorProtocol` |
| `ObservationSinkProtocol` | `record(obs) -> None`；`render(output_path=None) -> str` | 观测落盘与可视化渲染 | `core.py:ObservationSinkProtocol` |
| `VisualizableProtocol` | `export_visualization(output_path=None) -> str`（`runtime_checkable`） | 独立可视化导出，不污染评估协议 | `core.py:VisualizableProtocol` |
| `QualityEvaluatorProtocol` | `async evaluate(item) -> float` | 评估器统一契约（外部包 `protocols.evaluation`） | `core.py:EvaluationObservabilityDecorator` |

## 数据流转与约束
1. 文本提取：`_default_extract_text` 按 `information → content → text → page_content` 顺序取首个字符串字段，兜底 `str(item)`；与 `quality_evaluator._default_extract_text` 实现一致（两处重复定义，修改需同步）。
2. ID 提取：`_default_extract_id` 兜底 `anon_{id(obj)}`，故未带业务 ID 的对象无法跨进程聚合（缺口：无去重策略定义，置信度：中）。
3. 指标合并：多算子输出同键时后写覆盖，顺序取决于 `create_many` 的注册/显式顺序，无命名冲突保护。
4. `frozen=True` 禁止改字段，但 `metrics` 内部 dict 仍可变（浅不可变）。
5. 上下文默认值 `tr_none`/`sess_none`；`SessionRoutingFileHandler` 对 `sess_none`/`sess_unknown`/`sess_gateway` 与空值直接跳过落盘。

## 关联
- [[repos/infra/submodules/可观测性与质量治理/api-both]]
- [[repos/infra/submodules/可观测性与质量治理/constrains]]
- [[repos/infra/submodules/可观测性与质量治理/feature-coupling]]
- [[repos/infra/flows/Worker装配与执行链/主干流程]]
