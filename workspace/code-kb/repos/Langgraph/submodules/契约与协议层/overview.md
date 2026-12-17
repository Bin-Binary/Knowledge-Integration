---
title: 契约与协议层 · 子模块概览
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
public-entry:
  - protocols/__init__.py
  - schemas/__init__.py
depends-on: []
sources:
  - sources/Langgraph/protocols/__init__.py
  - sources/Langgraph/protocols/agent.py
  - sources/Langgraph/protocols/registry.py
  - sources/Langgraph/protocols/budget.py
  - sources/Langgraph/protocols/routing.py
  - sources/Langgraph/protocols/planning.py
  - sources/Langgraph/protocols/recovery.py
  - sources/Langgraph/protocols/evaluation.py
  - sources/Langgraph/protocols/llm.py
  - sources/Langgraph/protocols/sanitization.py
  - sources/Langgraph/protocols/persistence.py
  - sources/Langgraph/protocols/governance.py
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

# 契约与协议层 · 子模块概览

## 模块定义

**本仓唯一的依赖倒置契约源**：`protocols/**` 用 `typing.Protocol` 声明"能力形状"，`schemas/**` 用 pydantic 声明"跨边界数据形状"。两层都不含业务实现，也不持有运行期状态——它们存在的意义是让上层只依赖抽象（DIP），从而让 `infra/**` 与 `components/**` 的具体实现可替换、可测试替身。

本主题是全仓依赖图的**叶节点**：它不 import 任何仓内部件，全部 6 组上层子模块都直接或间接依赖它（见下方「被依赖」）。

## 职责与组成

| 包 | 职责 | 模块文件数 | 导出符号数（`__all__`） |
|---|---|---|---|
| `protocols/` | 能力契约（执行器、注册解析、预算、路由、规划、恢复、评估、LLM、清洗、持久化、人机协同） | 11 个域子模块 | 22 |
| `schemas/` | 数据契约（边界请求/响应、上下文窗口、决策、执行、计划、恢复、业务目录） | 8 个域子模块 | 30 |

`protocols` 的 11 个域子模块：`agent`、`registry`、`budget`、`routing`、`planning`、`recovery`、`evaluation`、`llm`、`sanitization`、`persistence`、`governance`。
`schemas` 的 8 个域子模块：`base`、`api`、`context`、`decision`、`execution`、`plan`、`recovery`、`intent_and_route_catalog`。

```mermaid
graph TD
    INIT_P["protocols/__init__.py: 扁平门面 + __all__ 收敛"] --> P1["agent / registry: 执行器与实例解析"]
    INIT_P --> P2["budget: BudgetAwareWorkerProtocol"]
    INIT_P --> P3["routing / planning / recovery: 调度流水线契约"]
    INIT_P --> P4["evaluation / llm / sanitization"]
    INIT_P --> P5["persistence: MemorySearchScope 等 5 项"]
    INIT_P --> P6["governance: HumanApprovalGateProtocol"]
    INIT_S["schemas/__init__.py: 扁平门面 + __all__ 收敛"] --> S1["base: 边界基类/枚举/流事件"]
    INIT_S --> S2["api / context: 会话边界与窗口"]
    INIT_S --> S3["decision / plan / execution / recovery: 运行时数据形状"]
    INIT_S --> S4["intent_and_route_catalog: 业务目录契约"]
```

## 对外提供的契约

- **`protocols/__init__.py` 的三条设计原则（源码注释原文口径）**：① 依赖倒置——跨模块依赖一律从本包导入 Protocol，严禁直接依赖实现类；② 门面收敛——屏蔽内部按领域拆分的子模块路径；③ 显式契约——严格用 `__all__` 控制公共符号，隐藏内部泛型与辅助类型。
- 入口页：[[repos/Langgraph/submodules/契约与协议层/api-both]]（逐条列出 22 个 Protocol 与 30 个 schema 符号）
- 数据结构细节：[[repos/Langgraph/submodules/契约与协议层/data-models]]
- 耦合点：[[repos/Langgraph/submodules/契约与协议层/feature-coupling]]
- 约束与已知缺陷：[[repos/Langgraph/submodules/契约与协议层/constrains]]

## 依赖关系

**依赖（出）：无。** `depends-on: []` —— 两个包只 import 标准库与第三方（`typing`、`enum`、pydantic），不 import 任何仓内模块，是本仓依赖图的叶节点。

**被依赖（入）：**

| 依赖方 | 依赖的契约（证据） |
|---|---|
| [[repos/Langgraph/submodules/配置与预算治理/overview]] | `config/business_config.py` 直接 import `schemas.intent_and_route_catalog` 的 `AgentBusinessConfig` / `IntentCatalog` / `RouteCatalog` 做业务目录校验；`infra/budget/keys.py` 的 `TaskTypeCatalogProtocol` / `ComplexityPolicyProtocol` 与 `infra/budget/resolution.py` 的 `BudgetCardSource` 在形态上复刻本包风格（但定义未落在本包，见 [[repos/Langgraph/submodules/契约与协议层/constrains]]） |
| [[repos/Langgraph/submodules/图编排内核/overview]] | 节点/条件边需要 `IntentResult` / `RouteDecision` / `AgentResponse` 等数据形状 |
| [[repos/Langgraph/submodules/图中间件管线/overview]] | `ContextWindowGuardProtocol`、`MemoryCommitterProtocol`、`RuntimeMemoryProtocol`、`ToolPrunerProtocol`、`HumanApprovalGateProtocol` |
| [[repos/Langgraph/submodules/基础设施适配层/overview]] | `StructuredLLMProtocol` / `StreamingLLMProtocol` |
| [[repos/Langgraph/submodules/运行时治理与持久化/overview]] | 持久化与人机协同相关契约 |
| [[repos/Langgraph/submodules/领域能力组件/overview]] | `PlannerProtocol` / `BudgetAwarePlannerProtocol` / `BudgetAwareWorkerProtocol` / `ExceptionRecoveryProtocol` / `QualityEvaluatorProtocol` / `AgentRegistrarProtocol` |

> 置信度说明：上表「证据」列仅 `配置与预算治理` 一行为直接源码 import 证据（`confidence: high`）；其余各行的"哪个子模块用哪条契约"是依契约命名与 Step #2 分层结论推断，`confidence: medium`，深挖对应流程时以实际 import 为准。

## 相关页面

- 仓级概览：[[repos/Langgraph/overview]] · 仓级架构：[[repos/Langgraph/architecture]]
- 仓级数据模型（汇总视图）：[[repos/Langgraph/data-models]]
- 流程候选清单：[[repos/Langgraph/candidate-flow]]（本主题为纯声明层，不承载流程；流程见「主控状态图 4+1 拓扑与非流式单轮问答」等条目）
