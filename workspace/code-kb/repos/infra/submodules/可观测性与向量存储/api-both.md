---
title: 可观测性与向量存储 - 对外与对内双套 API
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra/sources
sources:
  - observability/core.py:EvaluationObservabilityDecorator()
  - observability/core.py:_BasePluginRegistry.register()
  - observability/core.py:_BasePluginRegistry.discover()
  - observability/core.py:MetricRegistry.create_scoped()
  - observability/metrics/shannon_entropy.py:ShannonEntropyMetric.compute()
  - observability/sinks/html_chart_sink.py:HtmlChartObservationSink.render()
  - vector/local_embedder.py:LocalSentenceEmbedder.embed_text()
  - vector/qdrant_store.py:QdrantVectorStore.search()
confidence: high
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

# 双套 API：业务侧调用面 vs 插件侧扩展面

模块刻意拆成"**稳定的调用契约**"与"**开放的扩展契约**"两层，前者承诺不随插件增减而变，后者允许零侵入挂载。返回 [[repos/infra/submodules/可观测性与向量存储/overview]]。

## 1. 业务侧（对外）API

### 1.1 观测装饰器
- `EvaluationObservabilityDecorator`：包裹业务评估函数，在调用前后构造 `EvaluationObservation` 并分发给已启用的 Sink；支持 `export_visualization(output_path)` 直达可视化产物。
- 用法特征：业务函数签名与返回值不变，观测逻辑完全外置；Sink 组合通过构造参数/`create_many` 指定，未配置即静默降级。

### 1.2 指标算子
- `MetricCalculatorProtocol.name` → 指标键名（写入 `EvaluationObservation.metrics`）；
- `MetricCalculatorProtocol.compute(text, raw_item=None) -> Dict[str, float]`：`raw_item` 为可选原始样本，便于算子自行决定是否回看原文（内置 `ShannonEntropyMetric` 只依赖 `text`）。

### 1.3 Sink
- `record(obs)` 累积单条观测；`render(output_path=None) -> str` 产出并返回产物路径（`HtmlChartObservationSink` 输出单文件 HTML）。
- `VisualizableProtocol.export_visualization(output_path)` 是"直接要图"的快捷面，装饰器与 Sink 均实现它。

### 1.4 向量侧
- `EmbeddingProviderProtocol`：`dimension` / `embed_text(text)` / `embed_batch(texts)`。`LocalSentenceEmbedder` 默认 `BAAI/bge-small-zh-v1.5`、`cpu`、归一化输出；`embed_batch([])` 返回 `[]`（短路，不触发模型调用）。
- `VectorStoreProtocol`：`ensure_collection(name, dimension)` / `upsert` / `delete_by_filter` / `search(query_vector, filters, top_k=5)`。`QdrantVectorStore` 构造签名 `(path="./data/qdrant_db", url=None, api_key=None)`：给 `url` 走远程，否则本地目录持久化。

## 2. 插件侧（对内）API

| 方法 | 语义 | 备注 |
| --- | --- | --- |
| `register(name)` | 类装饰器，登记到对应注册表 | 内置算子/Sink 即由此自注册 |
| `discover(package_name=None)` | 基于 `pkgutil`/`importlib` 遍历包，导入即触发 `register` | 免手工 import 清单 |
| `create(name, **kwargs)` | 按名实例化单个插件 | 未知名字抛错由调用方兜底 |
| `create_many(specs, **kwargs)` | 批量实例化并组合 | 用于多 Sink 同时输出 |
| `create_scoped(...)` | 按作用域创建隔离实例 | 避免跨请求共享状态 |
| `get_shared(scope_key)` | 取（或懒建）进程级共享实例 | 复用昂贵资源（模型/客户端） |

`MetricRegistry` 与 `SinkRegistry` 继承同一 `_BasePluginRegistry`，仅泛型参数不同，故两套插件共享完全一致的注册/发现/作用域语义。

## 3. 调用示例（语义示意）
```python
@MetricRegistry.register("shannon_entropy")
class ShannonEntropyMetric(MetricCalculatorProtocol): ...

SinkRegistry.discover("infra.observability.sinks")   # 自动装载内置 Sink
decorator = EvaluationObservabilityDecorator(sinks=SinkRegistry.create_many(["html_chart"]))
decorator.export_visualization("./out/report.html")
```

## 4. 兼容性承诺
- 新增指标不改变 `EvaluationObservation` 字段，只新增 `metrics` 键；
- 新增 Sink 不改变装饰器签名；
- 更换 Embedder 仅需维持 `dimension` 与归一化约定，上层无需感知模型差异；
- 更换向量后端仅需实现 `VectorStoreProtocol`，`filters` 字典 DSL 由适配器自行翻译。

## 5. 上层调用方
实际落地的消费方是容灾编排与检索增强链路，参见 [[repos/infra/submodules/llm容灾适配/overview]]：可观测装饰器包住每次候选评估，向量侧为召回提供语义能力。分层总览见 [[repos/infra/architecture]] 与 [[repos/infra/overview]]。
