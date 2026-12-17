---
title: 契约与协议层 · 接口面（提供与依赖）
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
public-entry:
  - protocols/__init__.py
  - schemas/__init__.py
sources:
  - sources/Langgraph/protocols/__init__.py
  - sources/Langgraph/schemas/__init__.py
  - sources/Langgraph/schemas/execution.py
---

# 契约与协议层 · 接口面（提供与依赖）

## 一、本主题对外提供的接口

### 1.1 `protocols` —— 22 个能力契约（`__all__` 原文枚举）

| 域 | 导出符号 | 契约用途 |
|---|---|---|
| `agent` | `AgentProtocol`、`ToolCapableAgentProtocol` | 多态执行器（含工具能力标记） |
| `registry` | `AgentRegistrarProtocol`、`AgentResolverProtocol` | 执行器实例的注册与解析 |
| `budget` | `BudgetAwareWorkerProtocol` | D14 相位 2：执行器运行期轮次预算注入 |
| `routing` | `IntentRecognizerProtocol`、`RouterProtocol` | 意图识别与路由决策 |
| `planning` | `PlannerProtocol`、`BudgetAwarePlannerProtocol` | 宏观规划与预算感知规划 |
| `recovery` | `ExceptionMapperProtocol`、`ExceptionRecoveryProtocol` | 异常归类与恢复重放 |
| `evaluation` | `QualityEvaluatorProtocol` | 通用质量评估 |
| `llm` | `StructuredLLMProtocol`、`StreamingLLMProtocol` | 结构化输出与流式输出（注意：**并非** `ToolCallingLLMProtocol`，后者不在本包 `__all__` 中） |
| `sanitization` | `InputSanitizerProtocol`、`RawPayloadRepairerProtocol` | 输入清洗与原始载荷修复 |
| `persistence` | `ContextWindowGuardProtocol`、`ToolPrunerProtocol`、`MemoryCommitterProtocol`、`MemorySearchScope`、`RuntimeMemoryProtocol` | 上下文窗口守卫、工具裁剪、记忆提交、召回范围枚举、运行时记忆 |
| `governance` | `HumanApprovalGateProtocol` | 人机协同审批闸门 |

> 备注：`AgentProtocol` 与 `ToolCapableAgentProtocol` 在 `__all__` 中并列，但 `protocols/__init__.py` 的 import 语句只从 `.agent` 导入了 `AgentProtocol`——见 [[repos/Langgraph/submodules/契约与协议层/constrains]]。

### 1.2 `schemas` —— 30 个数据契约（`__all__` 原文枚举）

| 域 | 导出符号 |
|---|---|
| `base` | `BoundaryRequestSchema`、`DocumentedEnum`、`ImmutableSchema`、`LLMOutputSchema`、`SelfIntrospectable`、`AgentToken`（另 `StreamEvent` 已 import 但未列入 `__all__`） |
| `api` | `ChatTurnRequest`、`ChatTurnResponse` |
| `context` | `Message`、`RouteContext`、`WindowMetrics` |
| `decision` | `FallbackPlan`、`FallbackTrigger`、`IntentResult`、`RouteDecision` |
| `execution` | `AgentResponse`、`AgentStatus`、`AgentStep` |
| `plan` | `ExecutionPlan`、`PlanStep` |
| `recovery` | `FailureCategory`、`FailureContext`、`RecoveryOutcome` |
| `intent_and_route_catalog` | `AgentBusinessConfig`、`FastIntentRule`、`IntentCatalog`、`IntentCatalogItem`、`RouteCatalog`、`RouteTargetSpec`、`TargetDomain` |

### 1.3 消费方（谁在用这些契约）

- 装配与接入网关：以 `ChatTurnRequest` / `ChatTurnResponse` 定义 `/v1/agent/chat` 边界；以 `StreamEvent` 表达 SSE 事件（`StreamEvent` 未进 `__all__`，需从 `schemas.base` 直接导入）。
- 图编排内核 / 中间件：以 `IntentResult`、`RouteDecision`、`AgentResponse`、`WindowMetrics` 在节点间传递形状。
- 领域能力组件：以 `ExecutionPlan` / `PlanStep` 表达 DAG 计划，`FailureContext` / `RecoveryOutcome` 表达自愈输入输出。
- 配置与预算治理：`schemas.intent_and_route_catalog` 是业务目录（意图/路由）的唯一校验模型。

## 二、本主题依赖的外部接口

| 外部依赖 | 用途 | 证据 |
|---|---|---|
| 标准库 `typing`（`Protocol`、`runtime_checkable`、`Generic`） | 以结构化子类型表达能力契约，不要求显式继承 | `protocols/*.py` 全部为 `Protocol` 声明 |
| 标准库 `enum`（`str, Enum`） | 状态枚举基型，见 `AgentStatus(str, Enum)` | `schemas/execution.py:7` |
| `pydantic`（v2，`BaseModel` / 校验器） | schema 的字段声明与边界校验 | `schemas/**` 各模块；`config/business_config.py` 以 `model_validate` 消费 |
| 无外部服务/网络依赖 | 本主题是纯声明层，不发起 IO、不调 LLM、不读写文件 | 两包均为类型声明与数据模型 |

> 更完整的仓级外部依赖见 [[repos/Langgraph/api-depend]]；本仓对外接口面见 [[repos/Langgraph/api-surface]]。

## 三、返回

[[repos/Langgraph/submodules/契约与协议层/overview]] · [[repos/Langgraph/submodules/契约与协议层/data-models]] · [[repos/Langgraph/submodules/契约与协议层/constrains]]
