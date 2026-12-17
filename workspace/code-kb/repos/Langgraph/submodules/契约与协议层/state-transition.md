---
title: 契约与协议层 · 状态与生命周期
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
sources:
  - sources/Langgraph/schemas/execution.py
  - sources/Langgraph/protocols/__init__.py
  - sources/Langgraph/schemas/__init__.py
  - skills/okl-authoring/references/frontmatter-schema.md
---

# 契约与协议层 · 状态与生命周期

> 结论先行：**本子模块自身没有集中的对象状态机**——`protocols` 是无状态声明，`schemas` 是值对象与枚举容器。仓内真正的状态机（会话线程、DAG 检查点、自愈重试、预算解析回退）都不在本主题：预算解析回退见 [[repos/Langgraph/submodules/配置与预算治理/state-transition]]，会话/DAG 状态见 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 与 [[repos/Langgraph/submodules/领域能力组件/overview]]。

本页只登记**由本主题承载的两个状态枚举/生命期**，以及一次性的契约演进判据。

## 一、`AgentStatus` 执行状态枚举

- 定义位置：`schemas/execution.py:7`，`class AgentStatus(str, Enum)`（`str` 混入，可直接 JSON 序列化）。
- 承载语义：单次执行器调用（`AgentResponse` / `AgentStep`）的生命期状态，供 `graphs/execution` 节点、自愈节点与 SSE 事件消费。
- **已知局限**：本步仅确证"该枚举存在且为 `str, Enum`"，**成员取值未逐条取证**（不再重读源码，交由流程深挖阶段补齐）。

| 状态 | 进入条件 | 后继 | 依据 |
|---|---|---|---|
| （成员待取证） | — | — | `schemas/execution.py:7` 仅确证类声明 |

## 二、知识库契约页的接合生命期（契约视图特有）

契约页的 `status` 字段在本知识库中承担"跨仓契约接合程度"的状态语义（来源：`/skills/okl-authoring/references/frontmatter-schema.md`）：

```mermaid
stateDiagram-v2
    [*] --> draft: 新契约草稿
    draft --> partial: 只找到一端 producer/consumer
    partial --> active: 对端仓 ingest 进来, 补全双向链
    draft --> active: 两端齐全且双向闭环
    active --> deprecated: 契约废弃
```

| 迁移 | 触发 | 必须动作 |
|---|---|---|
| `draft` → `active` | 两端（producer/consumer）齐全 | 两端页面各自链回该契约页 |
| `draft` → `partial` | 仅找到一端 | 在 `global/architecture/coverage.md` 待接合边表登记一行 |
| `partial` → `active` | 对端仓被 ingest | 补全对端 + 双向链，把 coverage 对应行翻成"已接合" |
| `active` → `deprecated` | 契约废弃 | 相关 flow 解除引用 |

> 本主题本身是**仓内契约**（Protocol/Schema），不是跨仓契约页；此节的作用是给第 6 阶段的 `global/contracts/**` 提供判据引用，避免各处重新声明状态语义。

## 三、契约层无状态不变式（替代状态机的硬约束）

| 不变式 | 含义 | 违反后果 |
|---|---|---|
| 无实例状态 | `protocols` 的每个 Protocol 只有方法/属性声明，不持有可变状态 | 一旦持有状态即变成实现类，DIP 失效 |
| 无 IO | `schemas` 的校验不触发网络/磁盘 | 边界校验变成副作用点 |
| 叶节点依赖 | 两包只 import 标准库与 pydantic | 依赖方向反转，可能成环 |
| `__all__` 即公共面 | 导出集合变更 = 对外 API 变更 | 见 [[repos/Langgraph/submodules/契约与协议层/constrains]] R1 的现存不一致 |

## 四、相关页面

[[repos/Langgraph/submodules/契约与协议层/overview]] · [[repos/Langgraph/submodules/契约与协议层/data-models]] · [[repos/Langgraph/submodules/配置与预算治理/state-transition]]
