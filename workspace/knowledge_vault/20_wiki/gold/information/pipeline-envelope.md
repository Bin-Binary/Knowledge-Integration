---
type: data-entity
view: runtime
title: Pipeline Envelope
updated: 2024-05-20
sources:
  - path: components/internal_knowledge/schemas/pipeline_envelope.py
tags:
  - data-entity
  - pipeline
  - knowledge-engine
  - five-view-model
aliases:
  - 管线信封
  - PipelineEnvelope
---

# Pipeline Envelope

本页定义 [[internal-knowledge-engine]] 四阶闭合回路的**唯一传输载体** `PipelineEnvelope`，采用黑板模式承载各阶段间的数据流转。

> [!important] 契约锚点
> 本数据结构受 [[langgraph-system-spec]] §2.2 "内部知识引擎闭环" 约束，全链路禁止使用其他载体传递知识引擎内部数据。

## 字段清单

| 字段名 | 类型 | 阶段写入 | 说明 |
|--------|------|----------|------|
| `source_uri` | `SourceURI` | acquire | 信息采集源标识 |
| `raw_information` | `Information` | acquire | 原子信息单元 |
| `filtered_features` | `list[Feature]` | organize | 过滤与特征提取结果 |
| `relations` | `list[Relation]` | organize | 关系建模产物 |
| `ontology_cluster` | `OntologyNode` | organize | 本体聚拢结果 |
| `remaining_gap` | `str` | resolve | 运用阶段评估的剩余缺口 |
| `metadata` | `dict` | 全阶段 | 追踪、计时、调试等附加元数据 |

## 黑板模式语义

> [!tip] 只追加不覆盖
> 各阶段仅向 Envelope **追加**自己产出的字段，禁止修改或清除前序阶段的写入。这保证了全链路数据的可追溯性与幂等性。

```python
# ✅ 正确：追加本阶段产物
envelope.filtered_features = extracted_features

# ❌ 错误：覆盖前序阶段数据
envelope.raw_information = modified_info
```

## 与主控状态的边界

| 载体 | 作用域 | 生命周期 |
|------|--------|----------|
| `PipelineEnvelope` | 知识引擎内部四阶回路 | 单次闭环调用 |
| [[master-agent-state]] | 主控图全局流转 | 整个请求生命周期 |

> [!warning] 隔离声明
> `PipelineEnvelope` **不得**直接写入 `MasterAgentState`。仅 `resolve()` 阶段的 `remaining_gap` 可通过显式转换回写至主控状态，详见 [[master-agent-state]]。

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| consumed-by | [[internal-knowledge-engine]] | 作为四阶回路的唯一传输载体 |
| depends-on | [[langgraph-system-spec]] | 黑板模式与字段契约由 SPEC §2.2 定义 |
| relates-to | [[master-agent-state]] | 仅 `remaining_gap` 字段跨边界回写 |
