---
type: flow
view: logical
title: Recovery Loop Flow
updated: 2024-05-20
sources:
  - path: graphs/recovery_graph.py:create_recovery_node()
  - path: graphs/guards.py:wrap_recovery_node()
tags:
  - flow
  - recovery
  - resilience
  - five-view-model
aliases:
  - 自愈闭环流程
  - Recovery Node Flow
---

# Recovery Loop Flow

本页描述 Langgraph 主控图中 `recovery_node` 的**自愈闭环逻辑**，包括熔断机制、产物还原策略及环境恢复路径。

> [!important] 契约锚点
> 本流程是 [[master-graph-flow]] 中 `recovery_node` 节点的详细展开，受 [[langgraph-system-spec]] §2.1 拓扑约束。

## 自愈决策树

```mermaid
graph TD
    ENTRY --> check_attempts
    check_attempts -->|超过上限| FUSE_BREAK
    check_attempts -->|未超限| diagnose
    diagnose -->|可还原产物| RESTORE_AND_REROUTE
    diagnose -->|仅环境异常| RESET_AND_REINTENT
    diagnose -->|不可恢复| FUSE_BREAK
    RESTORE_AND_REROUTE --> routing
    RESET_AND_REINTENT --> intent_recognition
    FUSE_BREAK --> END
```

## 三条出口路径

| 路径 | 触发条件 | 目标节点 | 状态变更 |
|------|----------|----------|----------|
| 自愈成功且还原产物 | 异常可修复 + 中间产物有效 | `routing` | 保留 `execution_result`，重置 `_recovery_attempts` |
| 仅恢复环境 | 环境瞬态异常（如超时、连接断开） | `intent_recognition` | 清空 `execution_result`，递增 `_recovery_attempts` |
| 熔断或不可恢复 | `_recovery_attempts >= max_failover_attempts` 或诊断失败 | `END` | 写入错误响应，终止流转 |

## 熔断计数器

> [!warning] 熔断阈值
> `_recovery_attempts` 上限由 `AgentSystemConfig.exception_handling.max_failover_attempts` 配置，默认值为 3。达到上限后强制熔断，防止无限重试。

## 守卫包装

`wrap_recovery_node()` 在 `graphs/guards.py` 中为 recovery_node 提供统一的异常捕获与日志记录包装，确保所有异常均被观测组件捕获。

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| part-of | [[master-graph-flow]] | 本流程是主控图 recovery_node 的详细展开 |
| depends-on | [[langgraph-system-spec]] | 熔断阈值与出口路径由 SPEC §2.1 定义 |
| relates-to | [[master-agent-state]] | 读写 `_recovery_attempts` 与 `execution_result` 字段 |

> [!tip] 扩展指南
> 新增自愈策略时，应在 `diagnose` 阶段添加分支，并确保新路径仍收敛至上述三条出口之一，禁止新增第四条出口。
