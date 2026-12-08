---
title: DeepAgent 运行时装配 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/deepagent/subagents.py:SUBAGENT_INHERITED_READONLY_TOOLS
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner
confidence: medium
status: active
---

# 特性耦合

结论先行：本子模块是全仓的**耦合枢纽**——spec 一个字段的增删会同时牵动工厂、中间件、工具、后端、观测五处。改动前请按本页矩阵逐个确认影响面。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 变更风险 | 需同步修改 |
|---|---|---|---|
| backend 档位 | spec 决定用哪个 profile，工厂据此造 backend | 高 | 工厂分支 + 文档 + 工具可用性 |
| 工具集 | spec.tools 直接成为 agent 可调工具，装配期聚合注册表 | 高 | `tools/registry` 聚合、子智能体白名单 |
| 中间件链 | 顺序由注册表固定，spec 只开关部分特性 | 高 | [[repos/infra/submodules/横切中间件链/overview]] |
| 模型 | spec 内模型声明经 `extract_chat_models` 解析，通常被 ResilientChatModel 包裹 | 中 | [[repos/infra/submodules/LLM容灾适配/overview]] |
| 观测 | `enable_telemetry` 开关决定遥测中间件是否挂载 | 中 | 观测埋点与日志上下文 |
| 图缓存 | 同 spec 复用图，spec 变更必须使缓存失效 | 中 | 缓存键构造逻辑 |

## 强耦合点详解

1. **spec ⇄ 工具注册表**：工具不是传函数列表，而是走聚合注册表统一发现。因此"新增一个工具"往往不需要改 spec，却会在下次装配时自动出现——**隐式扩张**，需要显式过滤时才安全。
2. **子智能体 ⇄ 白名单**：`SUBAGENT_INHERITED_READONLY_TOOLS` 是"父能力的只读子集"这一业务约束的代码化。放宽白名单等于给子智能体开写权限，属安全相关变更，必须评审。
3. **中间件 ⇄ 观测/上下文窗口**：遥测中间件与上下文压缩中间件都读写同一次 run 的元数据，顺序颠倒会导致统计口径或裁剪时机错位。
4. **runner ⇄ 上层 graph**：runner 不做 checkpoint，因此"断点续跑"的能力实际由上层提供；把重试逻辑写在 runner 里会与上层冲突。

## 反向依赖

- 依赖 [[repos/infra/submodules/异常体系与声明式映射/overview]] 保证执行期异常有统一出口。
- 依赖 [[repos/infra/submodules/可观测性与向量检索/overview]] 提供上下文绑定，否则遥测数据无 trace 归属。
