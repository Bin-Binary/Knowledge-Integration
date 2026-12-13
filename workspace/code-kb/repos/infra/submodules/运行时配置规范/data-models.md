---
title: 运行时配置规范 · 数据结构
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

# 数据结构：运行时配置规范

## 核心结构

| 结构 | 定义位置 | 类型 | 作用 |
|---|---|---|---|
| `DeepWorkerSpec` | `deepagent/spec.py` | frozen 数据类 | worker 完整不可变配置 |
| `ResilientChatModel` | `deepagent/spec.py` | 聊天模型配置包装 | 承载韧性/灾备语义的模型描述 |

## `DeepWorkerSpec` 字段族（按语义分组）

| 字段族 | 语义 | 约束 | 置信度 |
|---|---|---|---|
| 身份族（name / description） | worker 标识与人读描述 | 必填、装配期用于路由与日志 | 高 |
| 模型族（model / backup_model） | 主模型与灾备模型 | `backup_model` 可选；协议族需兼容 | 中 |
| 工具族（工具白名单） | 允许装配的工具集合 | 与保留名过滤冲突项被剔除 | 中 |
| 技能族（技能目录来源） | 技能加载入口 | 受权限隔离约束 | 中 |
| 中间件族（中间件清单） | 治理链声明 | **列表顺序即洋葱序** | 高 |
| 提示词族（系统提示词 / AGENTS.md） | 指令来源 | 占位符语法与渲染器耦合 | 中 |

## 生命周期

```mermaid
flowchart LR
    A["构造 spec(frozen)"] --> B["作为 build_worker 入参读取"]
    B --> C["参与编译缓存键比较"]
    C --> D["运行期只读，无新副本"]
```

## 约束与风险

- 无独立的运行期状态字段：spec 不随执行变化，执行态数据归 [[repos/infra/submodules/运行时工厂与执行器/overview]] 的 `AgentStep` / `AgentResponse`。
- 字段集合变动应视为**破坏性配置变更**（序列化兼容与缓存键均受影响）。
- 字段精确名称与默认值未逐行核对，标 `confidence: medium`，待 deep-dive 回写。
