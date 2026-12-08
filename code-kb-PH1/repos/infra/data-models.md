---
title: infra 数据结构汇总
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/backends/permissions.py:PathAccessRule
  - sources/infra/observability/core.py
  - sources/infra/vector/qdrant_store.py
confidence: medium
status: active
---

# 数据结构汇总

结论先行：本仓有五组核心结构——**规格（spec）**、**恢复上下文**、**路径规则**、**异常规格**、**观测/向量记录**。它们分别锚定装配、容灾、安全、错误、观测五个面。

## 结构清单

| 结构 | 定义位置 | 关键字段（语义级） | 契约强度 |
|---|---|---|---|
| `DeepWorkerSpec` | `deepagent/spec.py` | worker_name、system_prompt、模型、tools、subagents、backend、开关 | 强（外部装配依赖） |
| `ModelRecoveryContext` | `llm/protocols.py` | scene、last_error、messages、kwargs、primary_call、backup_call、attempt | 强（策略扩展依赖） |
| `PathAccessRule` | `backends/permissions.py` | pattern、operations、mode、reason | 强（安全语义） |
| `FileOperation` | `backends/permissions.py` | read / write / edit / list / search | 强（枚举） |
| `BackendProfile` | `backends/factory.py` | ephemeral / wiki_restricted / local_sandbox | 强（配置契约） |
| `MiddlewareBuildContext` | `deepagent/middlewares/registry.py` | 开关、backend、观测钩子、窗口配置 | 中（内部） |
| 异常规格 | `registry_exception_mapper.py` | error_code、message、recoverable、suggested_action | 强（跨仓） |
| 观测上下文 | `observability/core.py` | trace、session、component、标签 | 中（内部/部署相关） |
| 向量记录 | `vector/qdrant_store.py` | id、vector、payload、collection | 中（部署相关） |

## 跨结构约束

1. **spec 是唯一装配输入**：其余结构都由装配期派生，不允许旁路注入。
2. **`PathAccessRule.operations` 与 `FileOperation` 同源**：新增操作类型必须同时扩枚举与规则表。
3. **`recoverable` 与容灾策略耦合**：异常规格说"可重试"，策略才允许重试。
4. **观测上下文字段基数敏感**：每请求唯一值（如 trace）不可作为聚合维度。

## 结构关系

```mermaid
classDiagram
    class DeepWorkerSpec
    class MiddlewareBuildContext
    class ModelRecoveryContext
    class PathAccessRule
    class ExceptionSpec
    DeepWorkerSpec --> MiddlewareBuildContext : 派生配置
    DeepWorkerSpec --> ModelRecoveryContext : 运行时新建
    MiddlewareBuildContext --> PathAccessRule : 守卫规则
    ExceptionSpec --> ModelRecoveryContext : 标注可恢复性
```

## 细分页面

- 规格：[[repos/infra/submodules/DeepAgent运行时装配/data-models]]
- 恢复上下文：[[repos/infra/submodules/LLM容灾适配/data-models]]
- 路径规则：[[repos/infra/submodules/受控文件后端与路径安全/data-models]]
- 异常规格：[[repos/infra/submodules/异常体系与声明式映射/data-models]]
- 观测与向量：[[repos/infra/submodules/可观测性与向量检索/data-models]]
