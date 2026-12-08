---
title: 可观测性与向量检索 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/__init__.py:bind_observability_context
  - sources/infra/observability/core.py
  - sources/infra/observability/legacy_context.py
  - sources/infra/observability/metrics/shannon_entropy.py
  - sources/infra/observability/sinks/html_chart_sink.py
  - sources/infra/quality_evaluator.py
  - sources/infra/vector/qdrant_store.py
confidence: medium
status: active
depends-on: []
---

# 可观测性与向量检索

结论先行：本子模块把"agent 干了什么、干得怎么样、能记住什么"三件事收口：`observability` 负责**上下文绑定与事件上报**，`quality_evaluator` 负责**质量打分**，`vector` 负责**语义检索**。三者共同服务于"可回放、可评估、可复用"。

## 定位与边界

- 属于 `infra` 层横切能力，被 runner/中间件/工具调用。
- 只做**记录与度量**，不做决策：观测不得改变执行路径（失败必须静默降级）。
- 向量检索只是存储适配，不做业务级记忆策略（何时写、写什么都由上层决定）。

## 成员构成

| 文件/包 | 职责 |
|---|---|
| `observability/core.py` | 上下文绑定/复位、事件与状态上报核心实现 |
| `observability/__init__.py` | 对外导出（`bind_observability_context`、`reset_observability_context`、全局 setup 等） |
| `observability/legacy_context.py` | 兼容旧上下文的桥接，保证历史代码可用 |
| `observability/metrics/shannon_entropy.py` | 熵类指标（输出多样性/不确定性度量） |
| `observability/sinks/html_chart_sink.py` | HTML 图表 sink，便于离线查看 |
| `quality_evaluator.py` | 质量评估器：按维度给出评分 |
| `vector/local_embedder.py` | 本地嵌入实现（免外部服务） |
| `vector/qdrant_store.py` | Qdrant 向量库适配 |

成员详页：[[repos/infra/submodules/可观测性与向量检索/api-both]]｜[[repos/infra/submodules/可观测性与向量检索/feature-coupling]]｜[[repos/infra/submodules/可观测性与向量检索/state-transition]]｜[[repos/infra/submodules/可观测性与向量检索/constrains]]｜[[repos/infra/submodules/可观测性与向量检索/data-models]]

## 设计要点

1. **上下文即粘合剂**：`bind_observability_context` 把 trace/session 等标识绑定到当前执行上下文，之后所有事件自动归属；`reset_observability_context` 负责清理，防跨请求串味。
2. **Sink 可插拔**：观测输出走 sink 抽象，控制台/HTML 图表/其他后端都只是 sink 实现。
3. **本地优先**：`local_embedder` 让向量能力在无外部服务时仍可用；`qdrant_store` 作为规模化后端。
4. **兼容层显式存在**：`legacy_context.py` 说明上下文 API 曾演进，新代码只能用 `core` 暴露的接口。

## 依赖关系

- 被依赖方：[[repos/infra/submodules/DeepAgent运行时装配/overview]]、[[repos/infra/submodules/横切中间件链/overview]]、[[repos/infra/submodules/LLM容灾适配/overview]]（attempt 级埋点）。
- 所属仓库：[[repos/infra/overview]]｜整体运行链路：[[repos/infra/architecture]]
