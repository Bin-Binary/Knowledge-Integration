---
type: flow
view: logical
title: Master Graph Flow
updated: 2024-05-20
sources:
  - path: graphs/master_graph.py:build_master_agent_graph()
tags:
  - flow
  - master-graph
  - langgraph
  - five-view-model
aliases:
  - 主控状态图拓扑
  - 4+1 Agent Graph
---

# Master Graph Flow

本页描述 Langgraph 智能体系统的**核心状态机拓扑**，由 `build_master_agent_graph()` 构建。该图是系统逻辑视图的中枢，所有请求均经此图流转。

> [!important] 契约锚点
> 本流程图严格受 [[langgraph-system-spec]] §2.1 约束，任何拓扑变更必须同步更新 SPEC 并记录 ADR。

## 拓扑结构

```mermaid
graph TD
    START --> intent_recognition
    intent_recognition -->|正常| routing
    intent_recognition -->|异常| recovery_node
    routing -->|正常| execution
    routing -->|异常| recovery_node
    execution -->|正常| END
    execution -->|异常| recovery_node
    recovery_node -->|自愈成功且还原产物| routing
    recovery_node -->|仅恢复环境| intent_recognition
    recovery_node -->|熔断或不可恢复| END
```

## 核心节点说明

| 节点 ID | 职责 | 关联组件 |
|---------|------|----------|
| `intent_recognition` | 意图识别 + entry_middlewares 洋葱层 | [[intent-recognition-component]] |
| `routing` | 路由决策（基于意图分发到对应 Agent） | — |
| `execution` | 多态 Agent 执行 + execution_middlewares | [[agent-application]] |
| `recovery_node` | 自愈闭环（带熔断计数器 `_recovery_attempts`） | [[recovery-loop-flow]] |

## 状态载体

全图以 [[master-agent-state]] 为唯一状态对象，各节点仅返回自己负责的增量字段（`total=False` 语义）。

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| depends-on | [[langgraph-system-spec]] | 本图拓扑由 SPEC §2.1 定义 |
| producer-of | [[master-agent-state]] | 本图驱动状态的增量更新 |
| relates-to | [[recovery-loop-flow]] | recovery_node 的详细自愈逻辑 |
| relates-to | [[intent-recognition-component]] | intent_recognition 节点的实现 |
| relates-to | [[agent-application]] | execution 节点的实际执行体 |

> [!warning] 拓扑冻结声明
> 该 4+1 拓扑为永久固定设计。新增节点必须通过 ADR 审批并同步更新 [[langgraph-system-spec]]。
