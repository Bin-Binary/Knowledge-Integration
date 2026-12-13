---
title: 运行时配置规范 · 接口
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/spec.py:ResilientChatModel
confidence: medium
status: active
---

# 接口：运行时配置规范
> 对外提供「worker 配置的构造与只读访问」，构造后不可变。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `DeepWorkerSpec` | frozen dataclass 构造 | worker 不可变配置描述 | 身份、模型、灾备模型、工具、技能、中间件、提示词字段 | spec 实例 | [[repos/infra/api-surface]] |
| `DeepWorkerSpec` 字段读访问 | 属性读取 | 工厂/运行器读取配置 | — | 字段值（不可写） | — |
| `ResilientChatModel` | 聊天模型配置包装类型 | 承载韧性/灾备语义，供适配层与中间件读取 | 基础模型配置 | 包装实例 | [[repos/infra/api-depend]] |
| 结构相等/哈希（隐含） | frozen 语义 | 支持编译缓存键比较 | 另一 spec | bool / hash | — |

## 调用方

- 本仓装配侧：[[repos/infra/submodules/运行时工厂与执行器/overview]]（`DeepAgentRuntimeFactory.build_worker(spec)`）
- 本仓渲染侧：[[repos/infra/submodules/子智能体装配与中间件链/overview]]（读取中间件清单与提示词配置）
- 宿主应用：经 [[repos/infra/overview]] 门面构造 spec
