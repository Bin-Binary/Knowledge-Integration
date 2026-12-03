---
type: data-entity
view: runtime
title: Master Agent State
updated: 2024-05-20
sources:
  - path: graphs/state.py:MasterAgentState
tags:
  - data-entity
  - state
  - langgraph
  - five-view-model
aliases:
  - 主控Agent状态
  - MasterAgentState
---

# Master Agent State

本页定义 Langgraph 主控图的**唯一运行时状态对象** `MasterAgentState`。该 TypedDict 是所有节点间数据传递的载体，采用增量更新语义。

> [!important] 契约锚点
> 本状态定义由 [[langgraph-system-spec]] §3.2 "状态增量更新" 条款约束。各节点仅返回自己负责的字段，禁止全量覆盖。

## 字段清单

| 字段名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `messages` | `list[AnyMessage]` | ✅ | LangChain 消息历史（原始框架类型） |
| `domain_messages` | `list[Message]` | ❌ | 经 `extract_domain_context_from_state()` 转换后的内部消息，防止框架类型泄漏 |
| `intent` | `IntentResult` | ❌ | 意图识别结果，由 `intent_recognition` 节点写入 |
| `routed_agent` | `str` | ❌ | 路由决策结果，由 `routing` 节点写入 |
| `execution_result` | `Any` | ❌ | Agent 执行产物，由 `execution` 节点写入 |
| `_recovery_attempts` | `int` | ❌ | 自愈熔断计数器，由 `recovery_node` 维护 |
| `remaining_gap` | `str` | ❌ | 知识引擎评估后的剩余缺口，驱动 [[internal-knowledge-engine]] 闭环 |

## 增量更新语义

```python
# ✅ 正确：仅返回本节点负责的字段
return {"intent": intent_result}

# ❌ 错误：全量覆盖会丢失其他节点的写入
return MasterAgentState(messages=..., intent=intent_result)
```

> [!tip] 消息隔离机制
> `domain_messages` 字段是系统防止 LangChain 类型泄漏的关键屏障。所有业务组件**必须**使用 `domain_messages` 而非 `messages`，详见 [[langgraph-system-spec]] §3.2。

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| produced-by | [[langgraph-system-spec]] | SPEC §3.2 定义增量更新规则 |
| consumed-by | [[master-graph-flow]] | 作为主控图的唯一状态载体 |
| relates-to | [[internal-knowledge-engine]] | `remaining_gap` 字段驱动知识闭环 |
| relates-to | [[pipeline-envelope]] | 知识引擎内部使用 PipelineEnvelope，与本状态解耦 |

> [!warning] 类型安全声明
> `messages` 字段保留 LangChain 原始类型仅为兼容入口适配层。所有内部处理必须通过 `domain_messages`，违反此约束视为架构违规。
