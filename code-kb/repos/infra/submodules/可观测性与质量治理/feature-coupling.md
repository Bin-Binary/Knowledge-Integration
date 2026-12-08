---
title: 可观测性与质量治理
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/__init__.py
  - sources/infra/observability/legacy_context.py:setup_global_observability_logging()
  - sources/infra/observability/legacy_context.py:ContextAndSanitizeFilter.filter()
  - sources/infra/observability/legacy_context.py:SessionRoutingFileHandler.emit()
  - sources/infra/observability/legacy_context.py:emit_component_status()
  - sources/infra/observability/core.py:SinkRegistry.create_scoped()
  - sources/infra/observability/core.py:EvaluationObservabilityDecorator.evaluate()
  - sources/infra/sanitization_pipeline.py:InputSanitizationPipeline.__init__()
  - sources/infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate()
confidence: medium
status: active
---

# 特性耦合：可观测性与质量治理
> 本子模块的能力通过四条隐式契约与外部耦合：ContextVar 全局上下文、日志记录约定（`session_id`/`<raw_payload>`）、协议包（`protocols.*`）与注册中心硬编码包路径。

## 跨模块耦合点
| 耦合对象 | 耦合方式 | 耦合内容 | 变更风险 | 证据 |
|---|---|---|---|---|
| 全仓组件 ↔ 上下文 | 进程内 ContextVar 隐式共享 | `trace_id` / `session_id` / `is_verbose` / `stream_queue` 四个变量，任一组件可读写，无显式传参 | 未 `reset_observability_context` 会造成协程上下文串味 | `legacy_context.py:bind_observability_context()` |
| 日志记录器 ↔ 脱敏过滤器 | LogRecord 字段约定 | 过滤器写入 `record.trace_id`/`record.session_id`，格式化器 `%(trace_id)s` 依赖之 | 自定义 Formatter 缺字段即抛格式化异常 | `legacy_context.py:ContextAndSanitizeFilter.filter()` |
| 网关 ↔ `emit_component_status` | 队列消息协议（dict） | `{"type": "component_status", "phase": ..., "message": ...}` 由 `_stream_queue_var` 中的 `asyncio.Queue` 承载 | 字段改名会静默打断前端遥测渲染 | `legacy_context.py:emit_component_status()` |
| 上游包装方 ↔ 日志脱敏 | 文本标记约定 | 非 verbose 时 `<raw_payload>...</raw_payload>` 被替换为 `[REDACTED_PAYLOAD]`；上游须用该标签包裹敏感原文 | 缺标记则载荷不被脱敏（缺口：标签定义方不在本子模块内，置信度：中） | `legacy_context.py:PAYLOAD_PATTERN` |
| 评估器 ↔ `protocols.evaluation` | 抽象协议实现 | `TwoStageQualityEvaluator` 与 `EvaluationObservabilityDecorator` 均实现 `QualityEvaluatorProtocol`，可互相嵌套包裹 | 协议签名变更需同步两处实现 | `quality_evaluator.py` / `core.py` |
| Guard 中间件 ↔ 清洗链 | 函数调用 | `abefore_agent` 中取末条 `HumanMessage` 调 `asanitize`，仅清洗该条 | 脏数据进入历史消息或工具返回时不被清洗（缺口：Guard 侧实现未在本子模块，置信度：中） | `sanitization_pipeline.py:InputSanitizationPipeline.asanitize()` |
| 注册中心 ↔ 插件包 | 硬编码包名自发现 | `_default_package` 固定为 `infra.observability.metrics` / `infra.observability.sinks`，模块名以 `_` 开头被跳过 | 包改名或目录迁移后插件静默丢失 | `core.py:MetricRegistry()` / `SinkRegistry()` |
| 多评估器 ↔ 共享 sink | 类级全局字典 `_shared_instances` | 同 `scope_key` 复用同一 sink 实例，跨请求共享累积观测 | 并发写 sink 需自身线程安全（缺口：sink 实现未在本次视野内，置信度：中） | `core.py:SinkRegistry.create_scoped()` |
| 公共 API ↔ `import *` | 模块导出顺序 | `__init__.py` 先 `from legacy_context import *` 再用 `__all__` 去重合并 | 新增 legacy 私有名或改 `__all__` 会波及全仓导入 | `__init__.py` |

## 功能特性与依赖
```mermaid
graph LR
    G["Gateway 请求入口"] -->|bind_observability_context| CTX["ContextVars"]
    CTX --> FIL["ContextAndSanitizeFilter"]
    FIL --> H1["agent.log / agent.error.log"]
    FIL --> H2["sessions/<sid>.log"]
    CTX --> Q["stream_queue → 前端遥测"]
    CTX --> LE["log_execution 装饰器"]
    G --> GD["Guard 中间件 abefore_agent"]
    GD --> SAN["InputSanitizationPipeline.asanitize"]
    W["Worker 评估装配"] --> DEC["EvaluationObservabilityDecorator"]
    DEC --> QE["TwoStageQualityEvaluator"]
    DEC --> MET["MetricRegistry 指标算子"]
    DEC --> SNK["SinkRegistry 观测后端"]
    DEC -->|export_visualization| HTML["可视化报告"]
```

## 时序要点
1. 请求进入：`bind_observability_context` → 业务链（`log_execution` 埋点）→ 评估装饰器 `evaluate`（先取内层分数，再采集指标，采集失败仅 warning）→ `export_visualization` → `reset_observability_context`。
2. 清洗时序：Guard `abefore_agent` 取末条 `HumanMessage` → `asanitize`（异步链：去控制字符 → 路径归一 → trim → `extra_steps`）→ 回写消息。
3. 落盘时序：任何 `logging` 调用 → 过滤器注入 ID 并脱敏 → 三路 handler 并行（全量、ERROR、按 session 分流）。

## 耦合与相关页面
- [[repos/infra/submodules/可观测性与质量治理/api-both]]
- [[repos/infra/submodules/可观测性与质量治理/constrains]]
- [[repos/infra/submodules/可观测性与质量治理/data-models]]
- [[repos/infra/flows/Worker装配与执行链/主干流程]]
