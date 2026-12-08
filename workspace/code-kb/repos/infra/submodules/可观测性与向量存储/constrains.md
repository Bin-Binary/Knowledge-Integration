---
title: 可观测性与向量存储 - 约束与禁用项
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra/sources
sources:
  - observability/core.py:_BasePluginRegistry.discover()
  - observability/core.py:ObservationSinkProtocol.render()
  - observability/legacy_context.py:ContextAndSanitizeFilter()
  - observability/sinks/html_chart_sink.py:HtmlChartObservationSink()
  - vector/local_embedder.py:LocalSentenceEmbedder.__init__()
  - vector/qdrant_store.py:QdrantVectorStore.ensure_collection()
confidence: medium
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

# 约束与禁用项

## 1. 结构性约束（不可协商）

| ID | 约束 | 违反后果 |
| --- | --- | --- |
| C1 | `infra.observability` / `infra.vector` 禁止 import 任何业务模块 | 破坏依赖倒置，形成循环依赖 |
| C2 | 核心（`core.py`）禁止直接 import 具体算子/Sink/Embedder/Store | 扩展需改核心，双向扩展失效 |
| C3 | 新增能力只能通过 Protocol 实现 + `register` 挂载 | 无法被 `discover` 发现 |
| C4 | 插件模块顶层禁止加载模型、建连接、读写文件等重操作 | `discover` 扫描阶段即被触发，启动变慢甚至崩溃 |
| C5 | `EvaluationObservation` 字段只允许新增、禁止改名/删除 | 已有 Sink 与历史产物 JSON 不可解析 |
| C6 | 集合创建必须显式传 `dimension`，且与 Embedder 维度一致 | 维度不符时写入直接报错 |
| C7 | 全模块统一 `Distance.COSINE` + 归一化向量 | 混用距离口径导致相似度不可比 |
| C8 | 领域层禁止 import `qdrant_client` / `sentence_transformers` 类型 | 后端绑定，无法替换 |

## 2. 运行期约束

1. **可选依赖不可硬绑**：`sentence-transformers`、`qdrant_client` 属重依赖，导入失败必须由调用方捕获并降级（例如改用关键词检索），不得在模块顶层无条件 import 后抛错阻断整个服务启动。
2. **模型加载昂贵**：`LocalSentenceEmbedder.__init__` 会真实加载模型权重，必须走 `get_shared` 复用，禁止逐请求 `create`。
3. **本地文件模式单写者**：`QdrantClient(path=...)` 依赖本地目录锁，多进程并发写同一 `path` 会冲突；生产必须切 `url` 远程模式。
4. **Sink 累积内存**：`record` 会把观测留在内存直到 `render`，长跑进程需分批渲染或定时清理，否则内存单调增长。
5. **渲染幂等性**：`render(output_path)` 只负责产出产物，不负责节流；同一路径重复渲染以最后一次为准。
6. **日志脱敏非万能**：`ContextAndSanitizeFilter` 基于正则，仅覆盖已知敏感模式，新形态密钥需补规则，禁止把脱敏当作唯一合规手段。
7. **`filters` DSL 边界**：仅支持等值、`MatchAny` 列表、`Range`（`$gte/$lte/$gt/$lt`）三类；OR 组合、嵌套 must_not 等复杂语义需扩展适配器，不可在领域层硬拼字符串。
8. **`top_k` 语义**：默认 5，`find_all` 式全量检索不可用；大 `top_k` 需评估延迟。

## 3. 反模式清单（禁止写法）

- ❌ 在业务模块内 `from infra.observability.metrics.shannon_entropy import ShannonEntropyMetric` 直接用具体类 —— 应走 `MetricRegistry.create("shannon_entropy")`。
- ❌ 为加一个新指标而修改 `EvaluationObservabilityDecorator`。
- ❌ 把 `EvaluationObservation` 当作跨服务传输 DTO 并依赖其内部结构。
- ❌ 用 `create_scoped` 包装模型加载（应 `get_shared`）；反之用 `get_shared` 缓存带请求态的对象（状态串味）。
- ❌ 在 `QdrantVectorStore` 之上再包一层领域语义方法后再接入其他后端（破坏可替换性）。
- ❌ 依赖 `_build_filter` 的私有性却从外部调用（私有方法，签名可变）。

## 4. 观测自身的可观测性
禁止为了观测而引入不可观测的静默失败：`discover` 中单个插件导入异常应被记录而非吞掉；Sink 的 `record` 异常不应中断业务主流程（业务可用性优先于观测完整性），但必须记 warning。整体基础设施边界参见 [[repos/infra/architecture]]、[[repos/infra/overview]] 与 [[repos/infra/submodules/可观测性与向量存储/feature-coupling]]；约束在上层场景中的实际踩坑点见 [[repos/infra/submodules/llm容灾适配/overview]]。
