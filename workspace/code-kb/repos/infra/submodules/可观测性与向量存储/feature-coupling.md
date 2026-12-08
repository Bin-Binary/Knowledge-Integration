---
title: 可观测性与向量存储 - 特性与耦合分析
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra/sources
sources:
  - observability/core.py:_BasePluginRegistry()
  - observability/core.py:EvaluationObservabilityDecorator()
  - observability/legacy_context.py:SessionRoutingFileHandler()
  - observability/legacy_context.py:ContextAndSanitizeFilter()
  - observability/sinks/html_chart_sink.py:HtmlChartObservationSink.record()
  - vector/qdrant_store.py:QdrantVectorStore._build_filter()
confidence: medium
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

# 特性与耦合

## 1. 特性清单

**F1 指标-观测-输出三段可插拔**
`compute`（算子）→ `EvaluationObservation`（载荷）→ `record`/`render`（Sink）三段彼此只通过数据类与 Protocol 通信，任一段可单独替换。

**F2 声明式注册 + 包扫描自发现**
`@Registry.register(name)` 一行声明即可挂载；`discover(package_name)` 用 `pkgutil` 遍历并 `importlib` 导入，把"新增插件"降级为"新增文件"，核心代码零改动。

**F3 三级实例生命周期**
`create`（一次性）/ `create_scoped`（请求或批次隔离）/ `get_shared`（进程级共享）覆盖"便宜对象随手建、昂贵对象全局复用"的两端。

**F4 日志侧会话路由与脱敏**
`SessionRoutingFileHandler` 按会话把日志分文件落盘，`ContextAndSanitizeFilter` 用 `contextvars` 注入会话/追踪上下文并用正则脱敏敏感串；两者都是标准 `logging` 扩展点，业务侧只写普通 `logger.info`。

**F5 异步友好**
`legacy_context.py` 引入 `asyncio` 与 `functools`，上下文通过 `contextvars` 传播，跨 `await` 不丢追踪信息。

**F6 向量侧双模式 + 统一余弦**
`QdrantVectorStore` 远程 `url` 与本地 `path` 二选一，集合一律 `Distance.COSINE`；`LocalSentenceEmbedder` 归一化输出，语义上把"内积≈余弦"对齐，避免换后端时相似度口径漂移。

**F7 条件 DSL 翻译**
`_build_filter` 把领域条件字典翻译为原生 Filter：`list` → `MatchAny`，`dict` 带 `$gte/$lte/$gt/$lt` → `Range`，标量 → `MatchValue`，`None`/空 → 不过滤。领域层因此无需 import `qdrant_client`。

## 2. 耦合分析

| 方向 | 耦合对象 | 强度 | 说明 |
| --- | --- | --- | --- |
| observability → protocols | 零/契约 | 弱 | 仅通过 Protocol 交接插件 |
| observability → 标准库 | logging / contextvars / asyncio | 强（有意） | 基础设施应贴合标准库，不再造轮子 |
| sinks → 产物 | `pathlib` / `json` / `datetime` | 弱 | 只写文件系统，不回传状态 |
| vector → `sentence-transformers` | 模型加载 | 强（运行期） | 缺失即不可用，需上层按需启用 |
| vector → `qdrant_client` | 客户端与模型类 | 强（运行期） | 由适配器吸收，绝不外泄到领域层 |
| 上层业务 → 本模块 | — | 单向 | 业务依赖 infra，infra 从不反向依赖业务 |

关键结论：**唯一允许的反向风险点是插件包的导入副作用**——`discover` 依赖"import 即注册"，若插件模块存在顶层重活（加载模型、建连接），扫描阶段就会被触发。因此约定插件模块顶层只做类定义与 `register`，实例化一律留给 `create*`。

## 3. 与上层场景的衔接
在 [[repos/infra/submodules/llm容灾适配/overview]] 一类场景中，可观测侧挂 `html_chart` Sink 观察降级质量分布，向量侧以 `LocalSentenceEmbedder` + `QdrantVectorStore` 承担语义检索；两者互不感知，只在业务编排层汇合。整体分层见 [[repos/infra/architecture]]，仓库级入口见 [[repos/infra/overview]]。

## 4. 可演进点
- Sink 目前以文件产物为主，未来可加流式/远端 Sink（不改装饰器）；
- 指标算子暂无超参 schema，命名空间靠字符串名，重名将覆盖需靠约定；
- `discover` 全量扫描在大包下偏慢，可按子包名精确指定。
