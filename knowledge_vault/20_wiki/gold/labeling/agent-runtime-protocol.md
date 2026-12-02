---
type: component
view: implementation
title: Agent Runtime Protocol
updated: 2024-05-20
sources:
  - path: api/server.py:AgentRuntimeProtocol
tags:
  - component
  - protocol
  - runtime
  - five-view-model
aliases:
  - Agent运行时协议
  - AgentRuntimeProtocol
---

# Agent Runtime Protocol

本页定义 Langgraph 系统的**Agent 运行时抽象协议** `AgentRuntimeProtocol`，规定所有 Agent 实现必须遵循的统一接口契约。

> [!important] 契约锚点
> 本协议由 [[langgraph-system-spec]] §3.2 "依赖倒置" 条款约束。[[agent-application]] 为本协议的官方实现。

## 协议方法

| 方法 | 输入 | 输出 | 说明 |
|------|------|------|------|
| `chat()` | `ChatRequest` | `ChatTurnResponse` | 同步对话入口 |
| `chat_stream()` | `ChatRequest` | `AsyncIterator[StreamEvent]` | SSE 流式对话入口 |
| `health()` | — | `HealthStatus` | 就绪状态探针 |

## 实现约束

- 所有方法必须支持 `trace_id` 上下文传播
- 流式响应必须遵循 SSE 打字机协议格式
- 异常必须经 `infra/exception_mapping.py` 统一转换，禁止原始异常泄漏

```python
# ✅ 正确：通过协议引用
runtime: AgentRuntimeProtocol

# ❌ 错误：直接依赖具体实现
runtime: ConcreteAgentRuntime
```

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| implemented-by | [[agent-application]] | AgentApplication 为本协议的官方实现 |
| depends-on | [[langgraph-system-spec]] | 协议设计受 SPEC §3.2 DIP 约束 |

> [!warning] 接口稳定性声明
> 本协议为系统对外契约，变更需经 ADR 审批并同步更新 [[langgraph-system-spec]] §5.2 双向链接表。
