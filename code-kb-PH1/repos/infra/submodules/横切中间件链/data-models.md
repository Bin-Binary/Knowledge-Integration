---
title: 横切中间件链 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/registry.py:MiddlewareBuildContext
  - sources/infra/deepagent/middlewares/context_window.py
confidence: medium
status: active
---

# 数据结构

结论先行：中间件层的数据结构极少——一个构建期上下文 `MiddlewareBuildContext`，加上 LangGraph 消息/工具调用这两类上游结构。复杂度在**行为**而不在**结构**。

## MiddlewareBuildContext

构建期只读容器，把分散在 spec 与运行环境中的信息聚合成中间件工厂的统一入参。

| 字段分组 | 内容 | 消费方 |
|---|---|---|
| 开关 | 遥测、in-task compaction 等布尔位 | 决定是否挂载对应中间件 |
| 后端 | 受控 backend 实例（含守卫） | 准入桥、路径归一 |
| 观测 | 观测上下文/钩子 | 遥测中间件 |
| 窗口配置 | 保留最近工具消息数、阈值 | 上下文裁剪 |

要点：**上下文只读**。中间件不得往这里写回运行期数据；运行期数据应随 LangGraph state 传递。

## 上游结构（本层只读不改）

| 结构 | 来源 | 本层用途 |
|---|---|---|
| 消息（Human/AI/Tool） | LangGraph / LangChain | 压缩目标 |
| 工具调用（name + args） | 模型输出 | 准入裁决与参数归一 |
| 工具返回（字符串/结构化） | 工具本体 | 裁剪与埋点 |

## 常量与阈值

| 名称 | 含义 | 维护提示 |
|---|---|---|
| 保留最近工具消息数 | 压缩时原样保留的尾部消息数量 | 与模型窗口同调 |
| 裁剪阈值 | 触发压缩的消息规模 | 过低损信息，过高无效 |
| 占位提示文本 | 压缩后替代原文的提示 | 需让模型知道内容被省略 |

## 结构关系

```mermaid
classDiagram
    class DeepWorkerSpec
    class MiddlewareBuildContext
    class MiddlewareChain
    class ToolCall
    DeepWorkerSpec --> MiddlewareBuildContext : 提取开关与配置
    MiddlewareBuildContext --> MiddlewareChain : 装配有序链
    MiddlewareChain --> ToolCall : 拦截与改写
```

字段级上位汇总见 [[repos/infra/data-models]]，与守卫共享的路径结构见 [[repos/infra/submodules/受控文件后端与路径安全/data-models]]。
