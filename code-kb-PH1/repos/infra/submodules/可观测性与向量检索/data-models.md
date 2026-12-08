---
title: 可观测性与向量检索 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/core.py
  - sources/infra/observability/metrics/shannon_entropy.py
  - sources/infra/quality_evaluator.py
  - sources/infra/vector/qdrant_store.py
confidence: medium
status: active
---

# 数据结构

结论先行：三类结构——**观测上下文**（标识集合）、**事件/指标记录**（一次上报）、**向量记录**（文本 + 向量 + 元数据）。它们共同决定日志与检索的可关联性。

## 观测上下文

| 字段（概念） | 语义 | 说明 |
|---|---|---|
| trace 标识 | 一次端到端执行的唯一标识 | 跨模块串联的主键 |
| session 标识 | 会话级标识 | 多轮对话归属 |
| component | 组件名（worker/工具/模型） | 过滤与聚合维度 |
| 附加标签 | 业务自定义键值 | 需控制基数 |

要点：所有后续事件自动携带该上下文，因此**字段基数**（如每请求唯一值）会放大存储成本。

## 事件 / 指标记录

| 要素 | 语义 |
|---|---|
| 时间与耗时 | 开始/结束时间戳，用于统计 |
| 状态 | 成功/失败/降级 |
| error_code | 失败分类，取值受异常映射约束 |
| 规模指标 | token 数、消息数、工具调用次数 |
| 负载 | 摘要化内容（脱敏后） |

熵类指标（`metrics/shannon_entropy.py`）用于度量输出多样性/不确定性，输入是词或字符分布。

## 质量评估结构

| 要素 | 语义 |
|---|---|
| 评估维度 | 多维度评分（如完整性、准确性、可读性） |
| 评分 | 数值或等级 |
| 依据 | 规则命中或模型给出的理由（需脱敏） |
| 兜底 | 无法评估时的默认分与标记 |

## 向量记录结构

| 要素 | 语义 | 约束 |
|---|---|---|
| id | 记录主键 | 稳定，可幂等覆盖 |
| vector | 嵌入向量 | 维度固定 |
| payload | 原始文本 + 元数据 | 必须脱敏；元数据用于过滤 |
| collection | 集合名 | 按用途/维度拆分 |

## 结构关系

```mermaid
classDiagram
    class ObservabilityContext
    class Event
    class VectorRecord
    ObservabilityContext --> Event : 事件自动归属
    Event --> VectorRecord : 摘要可入向量库
```

跨仓数据汇总见 [[repos/infra/data-models]]；观测数据的对外消费方式见 [[repos/infra/human-interfaces]]。
