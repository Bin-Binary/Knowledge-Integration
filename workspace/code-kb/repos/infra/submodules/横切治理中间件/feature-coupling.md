---
title: 横切治理中间件 · 特性耦合
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/middlewares/deepagent_bridge.py
  - sources/infra/middlewares/context_window.py
  - sources/infra/middlewares/telemetry.py
  - sources/infra/middlewares/tool_sanitizer.py
  - sources/infra/observability.py
confidence: medium
status: active
---

# 特性耦合：横切治理中间件
> 中间件之间的耦合是**时序 + 协议**双重耦合：位置决定优先级，协议决定能否插进链里。

## 耦合关系图

```mermaid
flowchart LR
    B([横切治理中间件]) -- 共享状态(contextvars) --> F1[可观测性基础设施]
    B -- 协议级耦合(中间件协议) --> F2[deepagents / langchain]
    B -- 时序耦合(洋葱序) --> F3[模型灾备切换中间件]
    B -- 时序耦合(洋葱序) --> F4[JSON 容错修复中间件]
    B -- 配置(清单顺序) --> F5[子智能体装配]
    F6[执行器轮次驱动] -- 直接调用 --> B
```

## 耦合的特性

- **可观测性基础设施**：共享 `contextvars` 上下文（`trace_id`/`session_id`）+ 脱敏函数，耦合点写在 `observability.py`。见 [[repos/infra/architecture]]。
- **deepagents / langchain 中间件协议**：协议级耦合，第三方升级可能改变拦截签名。见 [[repos/infra/api-depend]]。
- **模型灾备切换中间件 / JSON 容错修复中间件**：时序耦合——洋葱序里谁在内层决定"重试前是否已修复 JSON"的结果。
- **子智能体装配**：配置耦合——清单顺序是唯一真相源。
- **执行器轮次驱动**：直接调用耦合——每轮模型/工具调用都会经过。

## 耦合方式

| 机制 | 说明 | 方向 |
|---|---|---|
| 共享状态 | `contextvars` 中的 trace/session | 双向 |
| 协议级耦合 | 中间件拦截签名与协议转换 | 双向 |
| 时序耦合 | 洋葱序位置决定拦截先后 | 装配 → 运行 |
| 直接调用 | 执行器逐层调用中间件 | 单向 |

## 解耦边界与注意

- **牵连点**：调整任何中间件顺序 → 灾备重试、JSON 修复、清洗三者交互结果全变。
- **同步检查**：新增中间件必须同时确认①协议实现对齐②清单位置③并发无共享可变状态④遥测脱敏。
- **外部知识缺失**：洋葱链默认顺序与是否强制注入桥接中间件，源码未确证（低置信度），待 deep-dive 回写。
