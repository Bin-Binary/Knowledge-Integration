---
title: 契约与协议层 · 特性耦合
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
sources:
  - sources/Langgraph/protocols/__init__.py
  - sources/Langgraph/protocols/persistence.py
  - sources/Langgraph/protocols/governance.py
  - sources/Langgraph/protocols/budget.py
  - sources/Langgraph/schemas/__init__.py
  - sources/Langgraph/config/business_config.py
---

# 契约与协议层 · 特性耦合

本页记录"契约定义 ↔ 具体实现/装配点"的耦合关系：**契约被动一处，牵连哪些特性**。这一层没有逻辑实现，所以耦合点全部表现为"谁实现了它、谁在消费它"。

## 一、契约 → 实现/挂载点（影响传播）

| 契约 | 耦合的仓内特性 | 耦合方式 | 置信度 |
|---|---|---|---|
| `ContextWindowGuardProtocol` | 图级洋葱中间件 · 上下文守卫（context_guard） | 中间件实现该协议，在 LLM 调用前做窗口控熵/裁剪 | medium（依命名与 Step #2 中间件分层） |
| `MemoryCommitterProtocol` / `RuntimeMemoryProtocol` | 图级洋葱中间件 · 记忆提交（memory_commit）、同构记忆引擎 | 中间件在轮次收尾提交会话工作记忆 | medium |
| `ToolPrunerProtocol` | 上下文守卫 | 同属上下文裁剪能力簇，与窗口守卫一并挂在图级管线 | medium |
| `HumanApprovalGateProtocol` | 图级洋葱中间件 · 路由审批（route_approval） | 高危路由决策需人工放行，未放行则中断 | medium |
| `BudgetAwareWorkerProtocol` | 领域能力组件 · 池化子代理执行链、配置与预算治理 | 预算解析结果按执行器注入 `max_rounds` 等预算旋钮（D14 相位 2） | high（`protocols/budget.py` 注释明写"执行器运行期轮次预算注入"） |
| `PlannerProtocol` / `BudgetAwarePlannerProtocol` | 领域能力组件 · DAG 并发编排（`PlanAndSolveAgent`）、预算治理 | planner 既实现规划契约，又接受相位 1（粗键）预算约束 | high（含 4 级解析的相位 1/相位 2 定义，见 [[repos/Langgraph/submodules/配置与预算治理/overview]]） |
| `ExceptionMapperProtocol` / `ExceptionRecoveryProtocol` | 图编排内核 · recovery 自愈节点、失败自愈重放回路 | 异常先归类再选恢复策略 | medium |
| `IntentRecognizerProtocol` / `RouterProtocol` | 意图识别节点链路 / 路由决策节点链路 | 内核节点把识别与路由外包给组件实现 | medium |
| `QualityEvaluatorProtocol` | 运行时治理 · 反思/预算卡挖掘（reflection） | 质量评估结果作为固化与卡片证据来源 | low（推断，取决于 reflection 侧是否实现该协议） |
| `AgentRegistrarProtocol` / `AgentResolverProtocol` | 装配与接入网关 · 五阶段装配、执行器注册表 | 组合根注册具体执行器，运行时按路由 target 解析 | medium |
| `StructuredLLMProtocol` / `StreamingLLMProtocol` | 基础设施适配层 · LLM 洋葱切面 | 模型调用侧只认协议，切面在实现侧串联 | medium |

> 「耦合方式」为根据契约命名 + Step #2 分层结论的推断，标 medium；调用侧 import 证据需在 deep-dive（流程 2/4/7/8/11）中确认。

## 二、数据契约承载的业务耦合

- **`schemas.intent_and_route_catalog` 承载业务目录**：`IntentCatalog` / `RouteCatalog` / `AgentBusinessConfig` 把"系统支持哪些意图、每个意图路由到哪个 target_node"做成可校验的契约对象，由 [[repos/Langgraph/submodules/配置与预算治理/overview]] 的 `config/business_config.py:load_business_config()` 从 `config/intent_catalog.json` 与 `config/route_catalog.json` 加载并做**跨文件一致性快速失败**校验。
  - 由此形成一条双向耦合：**业务能力增删 = 改 json + 过 schema 校验**，不涉及代码改动；反之改 schema 会直接卡住启动期加载（fail-fast）。
  - 已知后果：`route_catalog.json` 的 `target_node` 只列出已注册执行器目标（如 `general_chat_agent`、`plan_solve_agent`），因此"某组件是否图可达"可由本契约直接判定——`components/incident_triage` 即因未出现在 `target_node` 而判定为非图可达（详见 [[repos/Langgraph/candidate-flow]] 观察位）。
- **`StreamEvent` 的契约耦合**：SSE 流式入口的事件形状由 `schemas/base.py` 定义但未进 `__all__`，因此流式相关代码必须直接 import `schemas.base`——这是一条容易踩的隐式耦合，见 [[repos/Langgraph/submodules/契约与协议层/constrains]]。

## 三、解耦设计意图（为什么这层这么薄）

- 所有跨模块依赖走 Protocol，使"换成测试替身"和"换成另一实现"不需要动调用方；
- `__all__` 作为唯一公共面，改动 `__all__` 即等价于一次对外 API 变更（含破坏性变更风险）；
- 契约层不 import 实现，因此它天然是全仓的**变更收敛点**：改契约影响全仓，改实现只影响自己。

## 四、相关页面

[[repos/Langgraph/submodules/契约与协议层/overview]] · [[repos/Langgraph/submodules/契约与协议层/api-both]] · [[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/architecture]]
