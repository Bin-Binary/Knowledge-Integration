---
title: 横切中间件链 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/registry.py
  - sources/infra/deepagent/middlewares/bridge.py
  - sources/infra/deepagent/middlewares/context_window.py:compact_tool_messages
  - sources/infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path
  - sources/infra/deepagent/middlewares/telemetry.py
confidence: medium
status: active
depends-on:
  - infra/受控文件后端与路径安全
  - infra/可观测性与向量检索
---

# 横切中间件链

结论先行：中间件链是 `infra` 对 agent 执行过程的**唯一横切注入点**。它按固定顺序串起"准入校验 → 工具参数洗白 → 上下文裁剪 → 观测埋点"，任何跨切面能力都应该加成中间件，而不是改 runner 或改工具。

## 定位与边界

- 位于 `deepagent/middlewares/`，由 `registry.py` 统一装配；`infra/middlewares/` 下的同名文件只是**向后兼容门面**（3~13 行，转导出新实现）。
- 只处理"每次调用都发生一次"的横切逻辑；一次性装配逻辑在 `factory.py`。
- 不持有业务状态，全部依赖构建期注入的上下文对象。

## 成员构成

| 文件 | 职责 | 关键符号 |
|---|---|---|
| `middlewares/registry.py` | 中间件注册与顺序装配 | `MiddlewareBuildContext`、中间件工厂列表 |
| `middlewares/bridge.py` | 把守卫能力桥接进工具调用路径 | 准入校验适配 |
| `middlewares/tool_sanitizer.py` | 工具调用参数归一（虚拟路径化） | `normalize_to_virtual_path` |
| `middlewares/context_window.py` | 上下文窗口治理、工具消息压缩 | `compact_tool_messages` |
| `middlewares/telemetry.py` | 遥测与执行状态上报 | 观测钩子 |

成员详页：[[repos/infra/submodules/横切中间件链/api-both]]｜[[repos/infra/submodules/横切中间件链/feature-coupling]]｜[[repos/infra/submodules/横切中间件链/state-transition]]｜[[repos/infra/submodules/横切中间件链/constrains]]｜[[repos/infra/submodules/横切中间件链/data-models]]

## 设计要点

1. **顺序即语义**：注册表显式编排顺序，而不是靠 import 顺序或优先级数字。改动顺序会改变校验与裁剪的时机，属高风险变更。
2. **开关驱动**：spec 中的布尔开关（如 `enable_telemetry`、in-task compaction）在构建期转换成"是否加入链"。因此"某能力没生效"最常见原因是开关没打开，而不是实现缺失。
3. **门面存活但无逻辑**：`infra/middlewares/deepagent_*.py` 保留只为不破坏既有 import 路径；新增代码必须直接引用 `infra.deepagent.middlewares`。
4. **失败不阻断**：遥测类中间件的异常被吞掉（旁路能力），而守卫类中间件的拒绝会阻断执行——两者容错等级不同，见 [[repos/infra/submodules/横切中间件链/constrains]]。

## 依赖关系

- 上游装配方：[[repos/infra/submodules/DeepAgent运行时装配/overview]]
- 依赖：[[repos/infra/submodules/受控文件后端与路径安全/overview]]（路径归一与准入）、[[repos/infra/submodules/可观测性与向量检索/overview]]（埋点上下文）
- 参与流程：[[repos/infra/flows/DeepAgent端到端执行流程/主干流程]]
- 所属仓库：[[repos/infra/overview]]
