---
title: 契约与协议层 · 数据结构
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
sources:
  - sources/Langgraph/schemas/__init__.py
  - sources/Langgraph/schemas/base.py
  - sources/Langgraph/schemas/api.py
  - sources/Langgraph/schemas/context.py
  - sources/Langgraph/schemas/decision.py
  - sources/Langgraph/schemas/execution.py
  - sources/Langgraph/schemas/plan.py
  - sources/Langgraph/schemas/recovery.py
  - sources/Langgraph/schemas/intent_and_route_catalog.py
---

# 契约与协议层 · 数据结构

> 证据口径：字段/符号名来自 `schemas/__init__.py` 的 import 与 `__all__` 原文枚举；字段语义为按命名与消费方用法推断（`confidence: medium`），已确证的字段在"已知字段"列单独标注。

## 一、基型（`schemas/base.py`）

| 类型 | 角色 | 已知字段 |
|---|---|---|
| `BoundaryRequestSchema` | 跨边界入参基型（HTTP 请求体等） | — |
| `ImmutableSchema` | 不可变值对象基型（决策、计划、结果类） | — |
| `LLMOutputSchema` | 模型输出结构基型（结构化输出校验） | — |
| `DocumentedEnum` | 带文档的枚举基型 | — |
| `SelfIntrospectable` | 可自省混入（供观测/上报取描述） | — |
| `AgentToken` | 执行器标识 token | — |
| `StreamEvent` | SSE 流式事件形状（**已 import 进 `schemas` 但未列入 `__all__`**） | — |

## 二、会话边界与上下文

| 类型 | 角色 | 已知字段 |
|---|---|---|
| `ChatTurnRequest` | `POST /v1/agent/chat` 与 `/chat/stream` 的请求体 | — |
| `ChatTurnResponse` | 非流式单轮响应体 | — |
| `Message` | 会话消息（与 `langchain_core.messages` 对齐的消息视图） | — |
| `RouteContext` | 路由上下文（供给意图/路由/执行器共享的上下文切片） | — |
| `WindowMetrics` | 上下文窗口度量（供 `ContextWindowGuardProtocol` 判定控熵） | — |

## 三、决策与执行

| 类型 | 角色 | 已知字段 |
|---|---|---|
| `IntentResult` | 意图识别结果（含意图与置信度语义） | — |
| `RouteDecision` | 路由决策结果；执行侧按其 `target_node` 分派执行器 | `target_node`（**已确证**：`config/route_catalog.json` 的 `RouteTargetSpec` 以 `target_node` 指目标节点） |
| `FallbackPlan` / `FallbackTrigger` | 兜底方案及其触发条件（`FallbackTrigger` 在 `__all__` 但未 import，见 constrains R1） | — |
| `AgentResponse` | 执行器统一出参 | — |
| `AgentStep` | 执行步骤记录（ReAct 步/工具调用步） | — |
| `AgentStatus` | 执行状态枚举，定义在 `schemas/execution.py:7`（`class AgentStatus(str, Enum)`） | 成员未逐条取证 |

## 四、计划与恢复

| 类型 | 角色 | 已知字段（源码消费方确证） |
|---|---|---|
| `ExecutionPlan` | 宏观规划产出的 DAG 计划 | `steps`、`declared_complexity`（`infra/budget/builder.py` 以 `getattr(plan, "steps"/"declared_complexity")` 读取，`high`） |
| `PlanStep` | 计划单步 | `step_id`、`assigned_node`、`depends_on`（`infra/budget/keys.py` 的 `dependency_depth`/`worker_signature` 直接读这三个字段，`high`） |
| `FailureCategory` | 失败归类（`__all__` 中声明但未 import） | — |
| `FailureContext` | 自愈输入上下文 | — |
| `RecoveryOutcome` | 恢复结果（重试/重放/降级等裁决输出） | — |

## 五、业务目录契约（`schemas/intent_and_route_catalog.py`）

| 类型 | 角色 |
|---|---|
| `IntentCatalog` | 意图目录（`config/intent_catalog.json` 的校验模型） |
| `IntentCatalogItem` | 单条意图条目 |
| `FastIntentRule` | 快速意图命中规则（规则式短路识别） |
| `RouteCatalog` | 路由目录（`config/route_catalog.json` 的校验模型） |
| `RouteTargetSpec` | 路由目标规格（含 `target_node`） |
| `TargetDomain` | 目标业务域 |
| `AgentBusinessConfig` | 意图目录 + 路由目录的组合根对象，由 `load_business_config()` 返回；**跨文件一致性在此快速失败** |

## 六、协议层"数据形状"（非 pydantic）

| 契约 | 说明 |
|---|---|
| `MemorySearchScope` | 记忆召回范围（枚举式值对象；`protocols/persistence.py` 导出，不是 Protocol 而是 scope 枚举） |
| `BudgetAwareWorkerProtocol` | 通过鸭子类型暴露预算注入点，实际预算数值由 `infra/budget` 的 `BudgetResolution.allocations` 提供，见 [[repos/Langgraph/submodules/配置与预算治理/data-models]] |

## 七、相关页面

[[repos/Langgraph/submodules/契约与协议层/overview]] · [[repos/Langgraph/submodules/契约与协议层/api-both]] · [[repos/Langgraph/data-models]]（仓级汇总） · [[repos/Langgraph/submodules/配置与预算治理/data-models]]
