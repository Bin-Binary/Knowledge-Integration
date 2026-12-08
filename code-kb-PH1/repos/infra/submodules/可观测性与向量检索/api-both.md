---
title: 可观测性与向量检索 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/__init__.py:bind_observability_context
  - sources/infra/observability/__init__.py:reset_observability_context
  - sources/infra/quality_evaluator.py
  - sources/infra/vector/qdrant_store.py
  - sources/infra/vector/local_embedder.py
confidence: medium
status: active
---

# 对外与对内接口

结论先行：可观测性对外只有**绑定/复位上下文 + 上报事件**两类接口；向量能力对外是**读写两个动作**。所有接口都必须"可缺省、失败静默"。

## 观测接口

| 接口 | 用途 | 契约 |
|---|---|---|
| `bind_observability_context(...)` | 把 trace/session/组件标识绑定到当前上下文 | 进入执行单元时调用，重复绑定需幂等或显式覆盖 |
| `reset_observability_context(...)` | 清理上下文 | 执行单元结束时必须调用（建议 try/finally） |
| 全局 setup（`observability` 导出） | 初始化 sink 与日志 | 幂等；未初始化时上报应静默 |
| 事件/状态上报 | 记录组件状态、执行进度、耗时 | 失败吞掉，不抛出 |
| `quality_evaluator` | 对输出打分 | 纯计算优先；模型参与的评估需可关闭 |
| sink 接口 | 输出落地（控制台/HTML 图表） | 新增 sink 不得要求改核心 |

## 向量接口

| 接口 | 用途 | 契约 |
|---|---|---|
| `local_embedder` | 文本 → 向量（本地实现） | 维度稳定；同文本向量一致 |
| `qdrant_store` | 写入/检索集合 | 集合与向量维度需匹配；连接失败需可降级 |
| 检索入口 | top-k 召回 | 需支持过滤条件（按集合/元数据） |

## 契约要点

1. **观测零侵入**：任何观测调用不得改变返回值、不得阻塞主路径；异常必须吞。
2. **上下文不跨请求**：绑定—使用—复位必须成对；未复位会导致日志串味（线上最难查的问题之一）。
3. **指标口径固定**：耗时统计点必须明确（开始/结束），token 统计点必须在裁剪之后（真实输入规模）。
4. **向量维度即契约**：换嵌入实现等于换维度，需重建集合并迁移。
5. **本地/远端二选一可切换**：上层不应感知是本地嵌入还是外部服务。

## 使用范式

```python
bind_observability_context(trace_id=..., session_id=..., component="worker")
try:
    run_worker()
finally:
    reset_observability_context()
```

## 相关页面

- 状态流转：[[repos/infra/submodules/可观测性与向量检索/state-transition]]
- 数据结构：[[repos/infra/submodules/可观测性与向量检索/data-models]]
