---
title: 子智能体装配与中间件链 · 数据结构
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/subagents.py
  - sources/infra/middlewares/deepagent_bridge.py
confidence: medium
status: active
---

# 数据结构：子智能体装配与中间件链

## 核心结构

| 结构 | 定义位置 | 作用 | 消费方 |
|---|---|---|---|
| 子智能体定义（subagent 描述） | `deepagent/subagents.py` | 单个 agent 的名称、描述、工具、提示词、中间件集合 | `create_deep_agent()` |
| 渲染上下文（占位符变量集） | `deepagent/subagents.py` | 工具/技能/约束等动态文本 | 提示词渲染单元 |
| 有序中间件列表 | 装配期构造 | 表达洋葱链次序 | 图编译 |
| `deepagent_bridge` 中间件对象 | `middlewares/deepagent_bridge.py` | 第三方协议 ↔ 内部中间件协议适配 | 图编译 |

## 形态要点

| 维度 | 说明 | 置信度 |
|---|---|---|
| 名称键 | agent 名作为工具可见性与路由的唯一键 | 中 |
| 提示词载体 | 渲染后的字符串指令，随 agent 定义下发 | 高 |
| 中间件载体 | 实例列表，顺序敏感、不可重排 | 高 |
| 工具载体 | 工具对象集合，已剔除保留名冲突 | 中 |

## 生命周期

```mermaid
flowchart LR
    A["spec + 工具集 + 技能集"] --> B["渲染指令文本"]
    B --> C["构造子智能体定义"]
    C --> D["组装有序中间件列表"]
    D --> E["交给 create_deep_agent() 编译"]
```

## 约束与风险

- 渲染结果被视作编译产物的一部分：上下文变化即需重编译。
- 结构体本身不落盘、不跨进程传递，因此无序列化兼容负担（低置信度）。
- 字段精确形态未逐行核对，标 `confidence: medium`。
