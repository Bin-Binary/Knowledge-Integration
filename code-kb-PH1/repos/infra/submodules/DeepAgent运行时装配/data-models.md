---
title: DeepAgent 运行时装配 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/subagents.py:prepare_subagents
confidence: medium
status: active
---

# 数据结构

结论先行：本子模块的公共数据结构只有一个——`DeepWorkerSpec`。它的字段就是装配 API 的全部"旋钮"，字段的默认值是隐性约定，新增字段必须先确认工厂是否会消费它。

## DeepWorkerSpec

- 定义：`sources/infra/deepagent/spec.py:DeepWorkerSpec`，pydantic v2 模型，`ConfigDict(frozen=True, arbitrary_types_allowed=True)`。
- 冻结语义：实例化后字段不可赋值；`arbitrary_types_allowed` 允许直接塞入 LangChain 模型/工具对象，因此**等于放弃了这部分字段的自动校验**，类型错误会推迟到装配期暴露。

### 字段分组（按用途）

| 分组 | 字段（示例） | 装配期消费者 |
|---|---|---|
| 身份 | `worker_name`（必填） | 日志、遥测、子智能体命名 |
| 行为 | `system_prompt`、指令类字段 | 直接进入 agent prompt |
| 模型 | 模型/模型列表声明 | `extract_chat_models` → 容灾包装 |
| 能力 | `tools`、工具过滤项 | 工具注册表聚合 |
| 协作 | `subagents` 声明 | `prepare_subagents` 派生 |
| 环境 | backend/工作区声明 | `BackendFactory.create` |
| 开关 | in-task compaction、telemetry 等布尔开 | 中间件是否挂载 |

> 精确字段名与默认值以 `spec.py` 源文件为准（本页不复制源码，避免漂移）。新增字段时务必在 `build_worker` 中显式消费，否则是"写了不生效"的死字段。

## 派生结构

| 结构 | 来源 | 说明 |
|---|---|---|
| 子智能体规格 | `prepare_subagents` | 从父 spec 复制模型与只读工具子集，轮次上限收紧 |
| 中间件构建上下文 | 注册表 | 聚合 spec 开关、backend、观测钩子后传给各中间件工厂 |
| 运行期元数据 | runner | 每次 run 新建，不写回 spec |

## 结构关系

```mermaid
classDiagram
    class DeepWorkerSpec
    class SubagentSpec
    class MiddlewareBuildContext
    class Graph
    DeepWorkerSpec --> SubagentSpec : prepare_subagents 派生
    DeepWorkerSpec --> MiddlewareBuildContext : 提供开关与 backend
    MiddlewareBuildContext --> Graph : 装配中间件链
    DeepWorkerSpec --> Graph : build_worker 编译
```

## 与全局契约的关系

模型与工具的声明形态跨越到模型提供方，相关契约见 [[global/contracts/LLMProvider协议]] 与 [[global/contracts/工具调用协议]]；字段级上位汇总见 [[repos/infra/data-models]]。
