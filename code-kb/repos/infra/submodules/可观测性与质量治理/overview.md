---
title: 可观测性与质量治理
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/observability/legacy_context.py:log_execution()
  - infra/observability/metrics/shannon_entropy.py:ShannonEntropyMetric
  - infra/sanitization_pipeline.py:InputSanitizationPipeline
  - infra/quality_evaluator.py:TwoStageQualityEvaluator
confidence: high
status: active
depends-on: []
---

# infra / 可观测性与质量治理 子模块概览
> 面向全仓提供零业务耦合的基础设施能力：全链路 trace/session 日志上下文与脱敏落盘、可复用的执行日志装饰器、LangChain 管道式输入清洗、两级（规则 + 语义）输出质量评估，以及把评估过程指标化的透明装饰器。

## 模块定义
本子模块负责实现 infra 层中「运行时可观测性」与「数据质量治理」两类横切能力：以 `infra.observability` 提供日志/trace 上下文与评估观测装饰器，以 `sanitization_pipeline.py` 提供输入清洗，以 `quality_evaluator.py` 提供输出质量评分。

## 子模块上下文
所属仓 [[repos/infra/overview]] 的横切基础设施节点。本子模块自身不实现业务语义，全部能力以装饰器、协议实现或纯函数形式被上游装配方按需引用，因此它与兄弟子模块的关系是「被依赖」而非「主动依赖」。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: 可观测性与质量治理"]
    Self -->|提供 input 清洗| Guard["Guard 中间件（调用方）"]
    Self -->|提供 evaluate 打分| Flow["Worker 装配与执行链（调用方）"]
    Self -->|提供 trace/log 上下文| All["全仓各组件"]
    Self -.->|实现协议| Proto["protocols.evaluation / InputSanitizerProtocol"]
```

## 模块职责与组织

```mermaid
graph TD
    LC["legacy_context: trace/session 上下文、脱敏过滤器、log_execution"] --> LOG["全局 logging handlers"]
    CORE["core: 三协议 + 双注册中心 + EvaluationObservabilityDecorator"] --> MET["metrics/ 指标插件"]
    CORE --> SNK["sinks/ 后端插件"]
    SP["sanitization_pipeline: Runnable 清洗链 + JSON 字节修复"] --> GUARD["Guard 中间件"]
    QE["quality_evaluator: TwoStageQualityEvaluator"] --> CORE
```

## 名词解释
- trace_id / session_id：请求级与单次会话级的关联标识，由 `contextvars.ContextVar` 承载，日志格式化器自动注入。
- verbose：日志详细开关，非 verbose 时 `<raw_payload>` 载荷与异常栈被脱敏/丢弃。
- MetricCalculatorProtocol / ObservationSinkProtocol：指标算子与观测后端的抽象契约，通过注册中心自发现。
- 两级评估（L1/L2）：L1 长度拦截 + 路由快筛（零 Token），L2 异步语义评分。

## 职责边界
**负责：**
- trace/session 上下文绑定与重置、日志格式化、按键脱敏、会话分文件落盘
- 执行耗时/异常日志装饰器
- 输入文本清洗（控制字符、Windows 路径、空白）与网关 JSON 字节修复
- 输出质量评分与评估过程指标采集、可视化导出

**不负责：**
- 键位/日志采样策略与分级规范（由装配方或运维配置决定，置信度：中）
- 何时调用清洗、清洗哪条消息（由 Guard 中间件决定，置信度：高）
- 质量阈值判定与拒答决策（由调用方流程决定，置信度：中）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `protocols.evaluation.QualityEvaluatorProtocol` | 评估器抽象契约 | [[repos/infra/api-depend]] |
| `protocols.InputSanitizerProtocol` / `RawPayloadRepairerProtocol` | 清洗与修复契约 | [[repos/infra/api-depend]] |
| LangChain `RunnableLambda` | 清洗链组合执行 | [[repos/infra/api-depend]] |

## 相关流程
- [[repos/infra/flows/Worker装配与执行链/主干流程]]
- [[repos/infra/submodules/可观测性与质量治理/api-both]]
- [[repos/infra/submodules/可观测性与质量治理/feature-coupling]]
- [[repos/infra/submodules/可观测性与质量治理/constrains]]
- [[repos/infra/submodules/可观测性与质量治理/data-models]]
- 依赖方：[[repos/infra/submodules/模型适配与容灾/overview]]
- 依赖方：[[repos/infra/submodules/横切治理中间件/overview]]
