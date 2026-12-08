---
title: 可观测性与向量存储（infra.observability + infra.vector）
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra/sources
sources:
  - observability/core.py:EvaluationObservabilityDecorator()
  - observability/core.py:_BasePluginRegistry.discover()
  - observability/metrics/shannon_entropy.py:ShannonEntropyMetric()
  - observability/sinks/html_chart_sink.py:HtmlChartObservationSink()
  - vector/local_embedder.py:LocalSentenceEmbedder()
  - vector/qdrant_store.py:QdrantVectorStore()
confidence: high
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

# 可观测性与向量存储

## 1. 定位
本子模块是 `infra` 层的两条**领域无关能力**：`infra.observability`（质量评估可观测性：指标算子 + 观测装饰器 + Sink 输出）与 `infra.vector`（向量化与向量检索适配：Embedder + VectorStore）。两者都只依赖 `protocols` 契约，不反向依赖任何业务模块，因此可被任意上层（LLM 容灾、检索增强、知识库构建等）零侵入复用。上层关系见 [[repos/infra/overview]] 与 [[repos/infra/architecture]]。

## 2. observability 结构
- `core.py`：数据与契约中枢。`EvaluationObservation` 是唯一观测载荷；`VisualizableProtocol`（`export_visualization`）、`MetricCalculatorProtocol`（`name` / `compute(text, raw_item)`）、`ObservationSinkProtocol`（`record` / `render`）构成三个端口；`_BasePluginRegistry` 提供 `register` / `discover` / `create` / `create_many` / `create_scoped` / `get_shared` 的通用插件注册能力，`MetricRegistry`、`SinkRegistry` 仅做类型特化；`EvaluationObservabilityDecorator` 是可叠在业务评估函数上的观测装饰器。
- `metrics/shannon_entropy.py`：内置指标算子 `ShannonEntropyMetric`，通过 `@MetricRegistry.register("shannon_entropy")` 自注册，是默认指标而非唯一指标。
- `sinks/html_chart_sink.py`：内置 Sink `HtmlChartObservationSink`，把累积的 `EvaluationObservation` 渲染为含图表的单文件 HTML。
- `legacy_context.py`：纯通用日志与实时遥测底座——`SessionRoutingFileHandler`（按会话路由日志文件）与 `ContextAndSanitizeFilter`（`contextvars` 注入会话/追踪上下文 + 正则脱敏），与业务零耦合。

## 3. vector 结构
- `LocalSentenceEmbedder`：基于 `sentence-transformers` 的本地向量化，默认模型 `BAAI/bge-small-zh-v1.5`、`device=cpu`、`normalize_embeddings=True`（余弦友好）；实现 `EmbeddingProviderProtocol`，暴露 `dimension` / `embed_text` / `embed_batch`（空列表短路）。
- `QdrantVectorStore`：Qdrant 适配器，实现 `VectorStoreProtocol`；有 `url` 走远程、否则降级 `path` 本地持久化；集合统一 `Distance.COSINE`；把领域层通用条件字典翻译为 Qdrant 原生 `Filter`。

## 4. 关键设计取向
1. **依赖倒置**：核心装饰器与注册表只认 Protocol，具体算子/Sink/Embedder/Store 由外部注入或自注册，新增能力不改核心。
2. **双向扩展**：既有"业务侧只调用"的稳定 API，也有"插件侧只注册"的开放 API，两侧通过命名空间与 `discover` 自发现衔接。
3. **可退役退化路径**：远程不可用即降级本地目录，缺依赖即由调用方决定是否启用，保证基础设施在开发态可跑通。

## 5. 延伸阅读
- 对外/对内两套 API：[[repos/infra/submodules/可观测性与向量存储/api-both]]
- 扩展点与耦合边界：[[repos/infra/submodules/可观测性与向量存储/feature-coupling]]
- 约束与禁用项：[[repos/infra/submodules/可观测性与向量存储/constrains]]
- 数据模型：[[repos/infra/submodules/可观测性与向量存储/data-models]]
- LLM 容灾场景中的实际调用方：[[repos/infra/submodules/llm容灾适配/overview]]
