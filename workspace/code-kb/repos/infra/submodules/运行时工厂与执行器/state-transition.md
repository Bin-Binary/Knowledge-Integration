---
title: 运行时工厂与执行器 · 状态迁移
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
confidence: medium
status: active
---

# 状态迁移规则：运行时工厂与执行器

## 状态定义

对象：**worker 图生命周期**（进程内，按 `thread_id` 维度缓存）

| 状态 | 语义 | 说明 |
|---|---|---|
| `declared` | 仅有 spec，未装配 | 初态 |
| `assembling` | 工厂正在装配（后端/工具/agent/中间件） | 瞬时 |
| `compiled` | 图已编译，等待首次执行 | 中间态 |
| `cached` | 图已缓存，供后续 `run()` 复用 | 稳态 |
| `executing` | 正在驱动 LLM 轮次 / 工具调用 | 每次 `run()` 内的瞬时态 |
| `interrupted` | 图级中断（`GraphInterrupt`）透传 | 终止性旁路，不可内部吞并 |
| `failed` | 装配或执行异常 | 终态（本 worker 实例内） |

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> declared
    declared --> assembling: build_worker(spec)
    assembling --> compiled: create_deep_agent() 成功
    assembling --> failed: 装配异常
    compiled --> executing: 首次 run()
    executing --> cached: 执行完成并写入 thread 缓存
    cached --> executing: 后续 run(同 thread_id)
    executing --> interrupted: 图级中断
    executing --> failed: 执行异常
    failed --> [*]
    interrupted --> [*]
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| `declared` | `assembling` | 调用 `build_worker(spec)` | 创建后端、聚合工具、构造 agent 与中间件链 |
| `assembling` | `compiled` | `create_deep_agent()` 返回 | 生成可执行图对象 |
| `assembling` | `failed` | 后端/工具/中间件构造异常 | 异常经映射层收敛为统一错误类型 |
| `compiled` | `executing` | 首次 `run(route_context, thread_id)` | 绑定 trace_id/session_id、清洗消息、启动轮次 |
| `executing` | `cached` | 本轮执行结束 | 图按 `thread_id` 入缓存，产出 `AgentStep`/`AgentResponse` |
| `cached` | `executing` | 同 `thread_id` 再次 `run()` | 复用缓存图，不重复装配 |
| `executing` | `interrupted` | 图抛 `GraphInterrupt` | **严格透传**，不转换、不吞并 |
| `executing` | `failed` | 模型/工具/后端异常且不可恢复 | 经 `RegistryExceptionMapper` 归一后上抛 |

## 迁移优先级与冲突

- **优先级**：`interrupted` 高于 `failed` 高于正常收敛；出现中断时不得再走异常归一分支。
- **互斥**：同一 `thread_id` 的 `cached → executing` 迁移要求串行（低置信度：源码未见显式锁，推断依赖调用方串行使用）。
- **终态**：`failed` / `interrupted` 在本次 `run()` 内为终态；下一次 `run()` 是否复用缓存图取决于失败是否污染图状态（源码未确证，低置信度）。
- **缓存一致性**：spec 为 frozen 且作为缓存键语义，spec 变化应产生新缓存条目而非就地刷新。
