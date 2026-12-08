---
title: 可观测性与向量存储 - 数据模型
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra/sources
sources:
  - observability/core.py:EvaluationObservation()
  - observability/core.py:MetricCalculatorProtocol.compute()
  - observability/sinks/html_chart_sink.py:HtmlChartObservationSink.record()
  - vector/local_embedder.py:LocalSentenceEmbedder.dimension()
  - vector/qdrant_store.py:QdrantVectorStore.upsert()
confidence: medium
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

# 数据模型

本模块的数据面分两块：**观测载荷**（内存数据类 + HTML 产物）与**向量载荷**（Protocol 定义的文档/命中结构 + Qdrant 物理落点）。返回 [[repos/infra/submodules/可观测性与向量存储/overview]]。

## 1. EvaluationObservation（观测载荷，`@dataclass`）
观测链路的唯一交换格式，由 `EvaluationObservabilityDecorator` 构造、Sink 消费。字段族（按用途归纳）：

| 字段族 | 语义 | 备注 |
| --- | --- | --- |
| 标识 | 记录 id、会话/追踪标识 | 与 `contextvars` 上下文对齐，便于跨日志串联 |
| 时间 | 采集时间戳 | 供 Sink 排序与图表横轴 |
| 输入 | 原始文本 / 原始样本引用 | 长文本建议只留引用，避免内存膨胀 |
| 指标 | `Dict[str, float]`，键为算子 `name` | 内置键 `shannon_entropy`；新增指标只增键 |
| 元信息 | 标签、附加属性 | 供过滤与分组渲染 |

约束：字段只增不改（见 `constrains.md` C5）；`metrics` 是开放字典而非固定列，是"多算子共存"的关键。

## 2. MetricResult 语义
`compute(text, raw_item=None) -> Dict[str, float]` 返回**扁平的 `指标名 → 数值` 映射**，单算子可一次产出多个键（例如熵值与去重率），但不允许嵌套结构——保证 Sink 无需理解算子内部语义即可渲染。

## 3. 向量侧契约（`protocols.vector_store`）

```text
VectorDocument    { id, text, vector: List[float], payload: Dict[str, Any] }
VectorSearchHit   { id: str, score: float, payload: Dict[str, Any] }
EmbeddingProviderProtocol  { dimension: int; embed_text(text); embed_batch(texts) }
VectorStoreProtocol        { ensure_collection(name, dim); upsert; delete_by_filter; search }
```

要点：
- `VectorDocument.payload` 是**用户自定义过滤维度**（如 `degree`、`source`、`tags`），与向量本身解耦；
- `VectorSearchHit.payload` 与写入时一致，且额外含保留键 `_text`；
- `id` 在文档侧可为任意可哈希标识，命中侧统一 `str`。

## 4. Qdrant 物理模型映射

| 逻辑 | 物理 |
| --- | --- |
| collection | `ensure_collection(name, dimension)`：`VectorParams(size=dimension, distance=COSINE)`，已存在则跳过 |
| point | `PointStruct(id, vector, payload)` |
| 正文 | `payload["_text"] = doc.text`，与 `doc.payload` 合并（同名键被 `doc.payload` 覆盖） |
| 过滤 | `list` → `MatchAny`；`{"$gte","$lte","$gt","$lt"}` → `Range`；标量 → `MatchValue`；全部塞入 `Filter(must=[...])` |
| 检索 | `query_points(query=vector, query_filter=..., limit=top_k)` → `hits.points` |

**保留键约定**：`_text` 由适配器写入，业务 `payload` 不应占用下划线前缀键，避免覆盖歧义。

## 5. 产物模型
- `HtmlChartObservationSink.render(output_path)` 输出**自包含单文件 HTML**：内嵌 `json` 序列化的观测序列 + `datetime` 生成时间，可直接分发归档，无需后端。
- 产物只承载展示所需字段，不含向量与原始大文本，避免二次泄露（脱敏职责在日志侧 `ContextAndSanitizeFilter`）。

## 6. 维度一致性契约
`LocalSentenceEmbedder.dimension`（默认模型 `BAAI/bge-small-zh-v1.5`）是集合 `size` 的唯一真源；更换模型即需重建集合。向量归一化保证余弦与内积同口径，跨后端迁移时 `score` 语义保持可比。耦合与选型讨论见 [[repos/infra/submodules/可观测性与向量存储/feature-coupling]]；这些模型在容灾候选评估与语义召回中的使用方式见 [[repos/infra/submodules/llm容灾适配/overview]]，仓库级定位见 [[repos/infra/overview]]。
