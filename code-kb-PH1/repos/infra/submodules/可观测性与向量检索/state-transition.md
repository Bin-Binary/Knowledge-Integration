---
title: 可观测性与向量检索 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/__init__.py:bind_observability_context
  - sources/infra/observability/__init__.py:reset_observability_context
  - sources/infra/observability/core.py
confidence: medium
status: active
---

# 状态迁移规则

结论先行：观测的生命周期由**上下文状态**决定：未绑定 → 已绑定 → 已复位。每步都简单，但"忘记复位"会让后续请求携带前一次的标识，属于典型隐性故障。

## 状态定义

| 状态 | 语义 | 上报行为 |
|---|---|---|
| `UNBOUND` | 无上下文 | 上报直接丢弃（或落默认桶） |
| `BOUND` | 上下文已绑定（trace/session/component） | 事件按标识归属 |
| `RESET` | 已复位，等同于 `UNBOUND` | 丢弃 |
| `MISBOUND`（异常态） | 绑定了但未复位，被下次请求覆盖/混用 | 数据串味，需告警 |

## 迁移图

```mermaid
stateDiagram-v2
    [*] --> UNBOUND
    UNBOUND --> BOUND: bind_observability_context
    BOUND --> RESET: reset_observability_context
    RESET --> UNBOUND: 视为等价
    BOUND --> MISBOUND: 异常路径未复位
    MISBOUND --> BOUND: 下次 bind 覆盖
```

## 迁移规则

| 规则 | 说明 |
|---|---|
| 成对使用 | 绑定与复位必须成对；建议 `try/finally` |
| 幂等绑定 | 同一执行单元重复绑定不产生嵌套混乱（覆盖或忽略需明确） |
| 复位必须彻底 | 清空所有维度（trace、session、component），不允许部分残留 |
| 未绑定可上报 | 未绑定时上报不得报错，只能丢弃或落到默认桶 |
| 并发隔离 | 不同执行单元的上下文互不可见（线程/协程局部） |

## 其他状态机

- **向量写入**：`PENDING → EMBEDDED → STORED`；嵌入失败可重试，存储失败需可观测。
- **评估打分**：`INPUT_READY → SCORED → REPORTED`；评估失败降级为"未评分"，不阻断主流程。

## 与其他模块的接缝

- 执行期状态见 [[repos/infra/submodules/DeepAgent运行时装配/state-transition]]；run 结束时必须调用复位。
- 中间件埋点时机见 [[repos/infra/submodules/横切中间件链/state-transition]]。
