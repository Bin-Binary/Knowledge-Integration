---
title: 运行时工厂与执行器 · 特性耦合
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/observability.py
confidence: medium
status: active
---

# 特性耦合：运行时工厂与执行器
> 执行器是整仓的收敛点：模型、工具、后端、可观测、异常五条链都在轮次内交汇。

## 耦合关系图

```mermaid
flowchart LR
    B([运行时工厂与执行器]) -- 直接调用 --> F1[模型适配与灾备]
    B -- 直接调用 --> F2[受控文件系统 / 本地沙箱后端]
    B -- 共享状态(编译缓存) --> F3[worker 图缓存]
    B -- 事件/上下文(trace_id) --> F4[可观测性基础设施]
    B -- 异常协议 --> F5[统一异常与声明式映射]
```

## 耦合的特性

- **模型适配与灾备**：耦合点 = 每轮模型调用的异常语义（瞬态 400 原地重发、切换 `backup_model`）。见 [[repos/infra/submodules/模型灾备切换中间件/overview]]。
- **受控后端**：耦合点 = 工具执行时的路径校验与错误文本格式。见 [[repos/infra/submodules/受控文件系统后端/overview]]。
- **worker 图缓存**：共享状态，键为 `thread_id` + spec；缓存污染会跨请求放大（低置信度）。
- **可观测性基础设施**：`contextvars` 承载 `trace_id`/`session_id`，`log_execution` / `emit_component_status` 在轮次内打点。见 [[repos/infra/architecture]]。
- **统一异常映射**：`RegistryExceptionMapper.map` → `FailureContext` → `DeepAgentExecutionError`。

## 耦合方式

| 机制 | 说明 | 方向 |
|---|---|---|
| 直接调用 | 调用模型、后端、工具注册表 | 执行器 → 下游，单向 |
| 共享状态 | worker 图缓存（进程内） | 双向（缓存影响行为） |
| 事件/回调 | 中间件在轮次内上报状态与遥测 | 中间件 → 执行器上下文 |
| 异常协议 | 异常类型与映射规格约定 | 双向（改规格需同步执行器处理） |

## 解耦边界与注意

- **牵连点**：改轮次推进策略 → 影响伪终止判定、滑窗折叠、`AgentStep` 语义。
- **同步检查**：改 `thread_id` 语义必须同步核对缓存键与并发隔离；改中断透传必须回归上游续跑用例。
- **外部知识缺失**：图缓存的失效与清理策略、并发保护机制未在源码确证（低置信度）。
