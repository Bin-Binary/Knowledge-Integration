---
title: 运行时工厂与执行器 · 接口
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/backends/factory.py:BackendFactory.create()
confidence: medium
status: active
---

# 接口：运行时工厂与执行器
> 两个主入口：`build_worker(spec)` 编译期装配、`run(route_context, thread_id)` 运行期驱动。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `DeepAgentRuntimeFactory.build_worker(spec)` | `build_worker(DeepWorkerSpec) -> worker` | 依据 spec 装配后端、工具、agent 与中间件链并编译图 | `spec`（frozen，只读） | worker（图 + 执行期依赖） | [[repos/infra/api-surface]] |
| `DeepAgentWorkerRunner.run(route_context, thread_id)` | `run(route_context, thread_id) -> AgentResponse` | 首次懒加载编译并缓存；驱动一轮或多轮执行 | `route_context`（路由与请求上下文）、`thread_id`（会话隔离键） | `AgentStep` / `AgentResponse` 收敛结果 | [[repos/infra/api-surface]] |
| `BackendFactory.create()` | 工厂静态/类方法 | 按 spec 选择并创建后端实现 | spec 后端相关字段 | 后端实例 | — |
| 中断透传 | 异常协议 | `GraphInterrupt` 等图级中断原样上抛 | 原始异常 | 原样异常 | [[repos/infra/api-depend]] |

## 调用方

- 仓外宿主应用：经 [[repos/infra/overview]] 门面获取工厂/运行器。
- 内部协作：[[repos/infra/submodules/子智能体装配与中间件链/overview]]（提供图实参）、[[repos/infra/submodules/横切治理中间件/overview]]（提供拦截器）。
- 编排场景：[[repos/infra/candidate-flow]]「Worker 编译装配流」「请求执行流」。

## 并发与重入（要点）

- `run()` 以 `thread_id` 隔离会话；同一 thread 的并发重入语义未在源码中确证（低置信度），调用方应避免同 thread 并发。
- worker 图缓存为进程内缓存，跨进程不共享。
