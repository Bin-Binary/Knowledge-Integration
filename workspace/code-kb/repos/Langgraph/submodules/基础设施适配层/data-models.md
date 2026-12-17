---
title: 基础设施适配层
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/infra/tools/registry.py:ToolProviderSpec
  - repos/Langgraph/infra/tools/registry.py:ToolProviderCatalog
  - repos/Langgraph/infra/event_bus/schemas.py:EventBusCatalog
  - repos/Langgraph/infra/deepagent/spec.py:DeepAgentSpec
confidence: medium
status: active
---

# 数据模型：基础设施适配层
> 适配层的数据模型以「**声明式清单 + 协议约束**」为主：工具提供者清单、事件目录、子代理 spec、向量条目与异常规格。字段级定义须以源码为准，本页固化归属与语义。

## 声明式清单模型
| 模型 | 归属文件 | 语义 | 关键字段（以源码为准） | 置信度 |
|---|---|---|---|---|
| `ToolProviderSpec` | `infra/tools/registry.py` | 描述「一个工具来源」：其提供者标识、装配参数与开关 | 提供者标识、参数、启用条件 | 中 |
| `ToolProviderCatalog` | `infra/tools/registry.py` | 多个 `ToolProviderSpec` 的清单集合，装配期按清单批量注册 | spec 集合 | 中 |
| `ToolProviderProtocol` | `infra/tools/registry.py` | 工具提供者的结构化协议（`Protocol`）：须能产出 `BaseTool` 集合 | 提供工具方法 | 中 |
| `IntegrationManifest` | `schemas/integration.py` | 外部集成（MCP/技能等）的声明式清单，装配阶段 `03_tools` 载入 | 集成条目、启用状态 | 中 |
| `EventBusCatalog` | `infra/event_bus/schemas.py` | 事件目录：合法事件名与载荷模型 | 事件名、载荷模型 | 中 |
| 子代理 spec（`infra/deepagent/spec.py`） | `infra/deepagent` | 定义一个池化子代理：系统提示、工具集、中间件组合、预算 | 提示、工具、中间件、预算 | 中 |

## 运行期对象模型
| 对象 | 归属 | 语义 | 生命周期 | 置信度 |
|---|---|---|---|---|
| `AggregatedToolRegistry` | `infra/tools/registry.py` | 聚合后的工具表，实现 `ToolRegistryProtocol` | 装配期构造，运行期只读复用 | 高 |
| `ResilientModel` 及策略链 | `infra/llm/resilient_model.py`、`strategies/*` | 包一层模型：结构化输出失败时按策略链修复/重试/降级 | 随适配器池存活 | 中 |
| `DeepAgentPool` | `infra/deepagent/pool.py` | 子代理池，运行期为每个子任务克隆上下文与中间件 | 随进程存活 | 中 |
| `McpClientManager` 的连接 | `infra/mcp/client_manager.py` | MCP 客户端连接态 | 进程存活期，随 lifespan 关闭 | 中 |
| `AsyncEventBus` 订阅关系 | `infra/event_bus/bus.py` | 事件名 → 订阅回调列表 | 装配期注册，运行期触发 | 中 |
| 向量条目 | `infra/vector/qdrant_store.py` | 文本 → 嵌入向量与元数据，供检索召回 | 持久化于 Qdrant | 中 |
| 异常规格（`ACTIVE_EXCEPTION_SPECS`）与恢复次序（`RECOVERY_PIPELINE_ORDER`） | `app/resilience_pipeline.py` | 异常 → 错误类别 → 恢复处理器的映射规格与管线次序 | 常量，import 期确定 | 高 |

## 数据流
```mermaid
flowchart LR
    CFG[配置与集成清单] --> SPEC[ToolProviderSpec / IntegrationManifest]
    SPEC --> REG[AggregatedToolRegistry]
    MCP[McpClientManager] --> REG
    SK[SkillCatalog] --> REG
    REG --> UP[上层领域组件 / 子代理 spec]
    VEC[文本] --> EMB[local_embedder] --> QD[qdrant_store] --> UP
    BUS[AsyncEventBus] --> SUB[内部知识引擎 / 反思订阅者]
```

## 存储与持久化
- 适配层自身**无自有持久化模型**：向量条目落 Qdrant，检查点落 SQLite（属 [[repos/Langgraph/submodules/运行时治理与持久化/overview]]），其余均为内存对象。
- 全仓字段级数据模型见 [[repos/Langgraph/data-models]]。
