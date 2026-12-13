---
title: 运行时工厂与执行器 · 数据结构
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
confidence: medium
status: active
---

# 数据结构：运行时工厂与执行器

## 核心结构

| 结构 | 定义位置 | 作用 | 生命周期 |
|---|---|---|---|
| `AgentStep` | `deepagent/runner.py` | 单步执行记录（轮次/工具调用/中间结果） | 单次 `run()` 内 |
| `AgentResponse` | `deepagent/runner.py` | 最终响应收敛体 | 单次 `run()` 返回 |
| `route_context` | 调用方传入 | 路由与请求上下文（模型选择、身份、参数） | 单次 `run()` |
| `thread_id` | 调用方传入 | 会话隔离与图缓存键 | 跨 `run()` 稳定 |
| worker（图 + 依赖） | `factory.build_worker()` | 可执行装配体 | 进程内长驻 |
| `FailureContext` | 异常映射层 | 失败上下文（用于归一为执行错误） | 异常路径 |

## 关键形态

| 维度 | 说明 | 置信度 |
|---|---|---|
| 分层结果模型 | `AgentStep`（过程）与 `AgentResponse`（终态）分离 | 高 |
| 缓存键 | `thread_id`（+ 隐含 spec 身份） | 中 |
| 上下文传递 | `trace_id` / `session_id` 经 `contextvars` 跨中间件传播 | 中 |
| 消息形态 | `langchain` 消息序列，清洗后进入模型 | 高 |

## 数据流

```mermaid
flowchart LR
    A["route_context + thread_id"] --> B["消息清洗 / trace 绑定"]
    B --> C["LLM 轮次(滑窗折叠)"]
    C --> D["工具调用(受控后端)"]
    D --> C
    C --> E["AgentStep 累积"]
    E --> F["AgentResponse"]
    C -.异常.-> G["FailureContext → DeepAgentExecutionError"]
```

## 约束与风险

- `AgentStep` 序列是调用方判断进度与续跑的依据，字段语义变更属破坏性变更。
- `AgentResponse` 不得携带中间态缓存对象引用，避免与图缓存产生生命周期耦合。
- 字段精确结构未逐行核对，标 `confidence: medium`，待 deep-dive stage 回写。
