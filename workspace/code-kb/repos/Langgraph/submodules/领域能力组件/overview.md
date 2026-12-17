---
title: 领域能力组件
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/submodules/契约与协议层
  - Langgraph/submodules/基础设施适配层
  - Langgraph/submodules/配置与预算治理
  - Langgraph/submodules/运行时治理与持久化
---

# Langgraph / 领域能力组件 子模块概览

> 本子模块是 Langgraph 仓的**业务内容层**：`components/**` 下 8 组领域组件——意图（`intent`）、路由（`routing`）、恢复（`recovery`）、规划编排（`planning`）、子代理池（`agents`）、内部知识引擎（`internal_knowledge`）、反思（`reflection`）、事件分诊（`incident_triage`）。
> 它们**不参与图拓扑**（拓扑归 [[repos/Langgraph/submodules/图编排内核/overview]]），而是被节点工厂「以工厂函数注入」进图中；其中 `incident_triage` 是**库级能力**，图不可达。

## 模块定义

负责 **「把主控图的一个节点/一段编排落成具体的业务算法」**：`components/planning` 提供宏观规划（`PlanAndSolveAgent`）与 DAG 并发编排中枢（`DagTaskDispatcher` + `DagStepRunner` + `StepRelayGovernor` + `StepPayloadManager`）；`components/agents` 提供池化通用子代理（`register_generic_pool_workers()`）与代理注册表；`components/intent` / `components/routing` / `components/recovery` 分别被 `graphs/intent_graph.py:create_intent_node()`、`graphs/routing_graph.py:create_routing_node()`、`graphs/recovery_graph.py:create_recovery_node()` 挂载；`components/internal_knowledge` 提供同构知识引擎（采集/整理/存储 + 记忆操作分发 + 事件订阅泵）；`components/reflection` 提供预算卡反思与挖掘（**零 LLM 自由度**）；`components/incident_triage` 提供三段式事件分诊引擎（`TriageEngine.triage()`）。

## 子模块上下文

所属仓与兄弟子模块见 [[repos/Langgraph/overview]]。

```mermaid
graph TD
    Parent["Langgraph 仓"] --> Self["本子模块：领域能力组件"]
    Self -->|InternalKnowledgeEngineProtocol / PlannerProtocol / AgentResolverProtocol / RuntimeMemoryProtocol| CONTRACTS["兄弟子模块：契约与协议层"]
    Self -->|LLM client / Kafka 风格事件总线 / 向量与存储适配| INFRA["兄弟子模块：基础设施适配层"]
    Self -->|BudgetResolver 输出 allocations / max_rounds / max_step_relays| CFG["兄弟子模块：配置与预算治理"]
    Self -->|DAG 检查点写读 + @log_execution + 控制论事件快照| RT["兄弟子模块：运行时治理与持久化"]
    KERNEL["兄弟子模块：图编排内核"] -->|节点工厂把本层算法挂进图| Self
    MW["兄弟子模块：图中间件管线 knowledge_rag"] -->|fast_retrieve + PipelineEnvelope| Self
```

- [[repos/Langgraph/submodules/图编排内核/overview]]：图节点是**薄壳**——`create_intent_node` / `create_routing_node` / `create_recovery_node` 只是把本层的组件适配成 `(state) -> dict` 形态；`execution` 节点按 `RouteDecision.target_node` 解析到本层的 `general_chat_agent` 或 `plan_solve_agent`。
- [[repos/Langgraph/submodules/图中间件管线/overview]]：`knowledge_rag` 中间件直接调本层的 `InternalKnowledgeEngineProtocol.fast_retrieve(PipelineEnvelope(...))`；`memory_commit` 依赖本层记忆提交契约。
- [[repos/Langgraph/submodules/契约与协议层/overview]]：`PlannerProtocol`、`AgentResolverProtocol`、`RuntimeMemoryProtocol`、`BudgetAwarePlannerProtocol`、`InternalKnowledgeEngineProtocol` 均来自该层。
- [[repos/Langgraph/submodules/配置与预算治理/overview]]：dispatcher 的两个相位预算（`_apply_phase_one_budget` / `_apply_phase_two_budget`）消费 `BudgetResolver.resolve_for_intent()` / `resolve_for_plan()`。
- [[repos/Langgraph/submodules/基础设施适配层/overview]]：`infra/llm`（`llm_client` 必须支持异步非阻塞并发调用）、`infra/event_bus`（`AsyncEventBus` 事件泵的载体）。
- [[repos/Langgraph/submodules/运行时治理与持久化/overview]]：DAG 检查点卡片 `dag_checkpoint:step_N` 的写读、控制论 `CulminationTrigger` 的消费。

## 模块职责与组织

```mermaid
graph TD
    EXEC(("execution 节点（图编排内核）")) --> ROUTER["代理注册表 agents/registry + general_chat_agent"]
    EXEC --> PSA["规划编排单元 planning/plan_solve_agent：PlanAndSolveAgent.run() 宏观规划"]
    PSA --> DISP["编排中枢 planning/dispatcher：DagTaskDispatcher 拓扑派发 + 检查点恢复 + 重规划"]
    DISP --> SR["单步执行单元 planning/step_runner：DagStepRunner（单步执行已下沉）"]
    DISP --> RG["接力治理 planning/step_runner：StepRelayGovernor + StepPayloadManager"]
    DISP --> POOL["子代理池 agents/generic_workers：register_generic_pool_workers()"]
    POOL --> LLM["基础设施适配层 infra/llm"]
    INTENT["意图单元 components/intent"] --> INTENTNODE(("intent_recognition 节点"))
    ROUTE["路由单元 components/routing：CatalogRouter"] --> ROUTENODE(("routing 节点"))
    RECOV["恢复单元 components/recovery"] --> RECOVNODE(("recovery 节点"))
    KB["同构知识引擎 internal_knowledge：acquisition / organization / storage / memory / bus_subscriber"] --> RAG(("图中间件管线 knowledge_rag"))
    KB --> TOOL["观察位 B：memory/router.MemoryOpRouter.dispatch() → memory/ops/*"]
    REFL["反思单元 reflection：subscriber + agent.ReflectionAgent.reflect() + budget_miner.mine_budget_card()"] --> KBCARD["预算卡（debug 候选区）→ 配置与预算治理 wiki_card 源"]
    TRIAGE["事件分诊 incident_triage：TriageEngine.triage()（库级，图不可达）"] --> ENV["TriageEnvelope"]
```

| 分组 | 源码 | 承担的职责 | 置信度 |
|---|---|---|---|
| 意图 | `components/intent/**` | 被 `graphs/intent_graph.py:create_intent_node()` 挂载的意图识别算法（候选流 5） | medium（类名未逐一核对） |
| 路由 | `components/routing/router.py:CatalogRouter`（`__init__.py` **只导出这一个类**） | 按 `config/route_catalog.json` 目录做目标节点匹配，产出 `RouteDecision`（候选流 6） | high |
| 恢复 | `components/recovery/**` | 被 `graphs/recovery_graph.py:create_recovery_node()` 挂载的失败自愈与重放（候选流 7）；`failed_stage` 前缀归一化由主图 `_route_after_recovery` 消费 | medium |
| 规划 | `components/planning/plan_solve_agent.py:PlanAndSolveAgent.run()` | 宏观规划与 DAG 并发编排执行（候选流 8）；实现 `PlannerProtocol` / `BudgetAwarePlannerProtocol` 的 `apply_budget()` | high |
| 编排中枢 | `components/planning/dispatcher.py`（201 行） | 「宏观编排中枢：拓扑派发、检查点恢复、重规划；**单步执行已下沉至 `step_runner.py`**」（文件头注释） | high |
| 单步/接力 | `components/planning/step_runner.py`、`step_payload.py` | `DagStepRunner`（单步执行、`update_runtime(relay_governor=, max_worker_rounds=)`、`relay_events` 计数）、`StepRelayGovernor`（接力）、`StepPayloadManager`（步骤载荷，持 `runtime_memory`） | high |
| 子代理池 | `components/agents/generic_workers.py:register_generic_pool_workers()`、`registry.py`、`general_chat_agent` | 池化通用 worker 注册与按 `AgentResolverProtocol` 解析（候选流 11） | high |
| 同构知识引擎 | `components/internal_knowledge/{acquisition,organization,storage,memory,bus_subscriber,protocols,schemas,factory}` | 采集→整理→存储三段流水线 + `memory/router.py:MemoryOpRouter.dispatch()` 工具分发（观察位 B）+ `bus_subscriber` 事件泵（`on_task_verified_success()` / `on_environment_alert()`） | high |
| 反思 | `components/reflection/{subscriber,agent,budget_miner}` | `on_task_verified_budget_reflection()` 订阅 → `ReflectionAgent.reflect()` → `mine_budget_card()` 纯函数挖卡 → `render_budget_card()`；三条设计原则见下 | high |
| 事件分诊 | `components/incident_triage/engine.py:TriageEngine.triage()` | `PluginRegistry("stage","stages")` 驱动的 `coarse_classify → kb_advisor → post_route_action` 三段流水线，出参 `TriageEnvelope`；**非图可达**（`config/route_catalog.json` 的 `target_node` 只有 `general_chat_agent`×2 + `plan_solve_agent`；仅 `tests/test_incident_triage.py` 引用） | high（本轮 grep 核实） |

## 名词解释

术语全文见 [[repos/Langgraph/glossary]]，此处只列本子模块特有者。

- **编排中枢（dispatcher）**：只管「哪几步可并发、失败怎么重规划、断点怎么恢复」；每一步跑什么（**单步执行**）已下沉给 `DagStepRunner`。
- **接力（relay）**：单步跑满轮次预算时的**阶段性交卷**，由 `StepRelayGovernor` 计数（`max_step_relays` 上限，`step_runner.relay_events` 记录已用次数）。
- **重规划（replan）**：DAG 批次失败后重建剩余计划，`max_replans` 为上限；`_run_dag_batch` 的 `prior_completed` 参数保证**重规划断点续传**。
- **相位 1 / 相位 2 预算收紧**：相位 1（plan 未生成）用粗键（`resolve_for_intent`）收紧 planner 自身探测轮次；相位 2（plan 已生成）用细键（`resolve_for_plan`）**即时重建** semaphore、`_max_replans`、`_max_step_relays`、`StepRelayGovernor`。只收紧不放开。
- **零 LLM 自由度**（反思组件原则一）：候选值由**纯函数**从数值快照推导，模型只负责叙述、不裁决数值。
- **debug 候选区**（原则二）：反思产物只写 debug 候选区，晋升 gold/release 由三阶段治理规则把关。
- **注册自发现**（原则三）：订阅者以装饰器注册到事件总线，**新增反思维度不改装配层**。
- **同构知识引擎**：`InternalKnowledgeEngineProtocol` 的实现，一次问题（`ResolveProblem`）→ 多源采集（`SourceURI` / `SourceScheme`）→ 产出 `PipelineEnvelope` / `ResolutionOutcome`。
- **双轨异常**：模型/网络异常直接透传由全局恢复节点处理；**知识库业务阻断**（工作区路径越界、缺失上下文、全源采集失败）抛 `KnowledgePipelineError`（继承 `AgentBusinessError`）。

## 职责边界

**负责:**

- 意图识别、路由匹配、失败恢复三类**节点算法的实现**（拓扑与挂载由内核负责，`confidence: high`）。
- 宏观规划 + DAG 并发编排 + 单步执行 + 接力/重规划计数（`confidence: high`）。
- 同构知识引擎的采集/整理/存储与记忆操作分发，以及**事件驱动的知识泵**（`confidence: high`）。
- 反思挖卡（纯函数）+ 预算卡渲染（`confidence: high`）。
- 事件分诊三段流水线（库级能力，当前图不可达，`confidence: high`）。

**不负责:**

- 图拓扑、条件边、熔断判据（由 [[repos/Langgraph/submodules/图编排内核/overview]] 负责，`confidence: high`）。
- 上下文守卫/审批/记忆提交的**挂载**（由 [[repos/Langgraph/submodules/图中间件管线/overview]] 负责，`confidence: high`）。
- 预算数值的计算与四层回退（由 [[repos/Langgraph/submodules/配置与预算治理/overview]] 负责；本层只 `apply_budget` 与重建信号量，`confidence: high`）。
- LLM 调用细节、事件总线实现、向量库与文件存储的底层适配（由 [[repos/Langgraph/submodules/基础设施适配层/overview]] 负责，`confidence: high`）。
- 会话目录整目录回收（由 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 的 `SessionGc` 负责；本层的 `memory/retention_gc.py` 只做**会话记忆条目**淘汰，`confidence: high`）。
- ⚠️ `docs/spec/**` 声称的 `components/agents/knowledge_agent.py` **在仓库中不存在**——一律以源码为证据，不照抄 SPEC（`confidence: high`）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| [[repos/Langgraph/submodules/契约与协议层/overview]] | `PlannerProtocol`、`AgentResolverProtocol`、`BudgetAwarePlannerProtocol`、`RuntimeMemoryProtocol`、`InternalKnowledgeEngineProtocol`、`AgentBusinessError` | [[repos/Langgraph/api-depend]] |
| [[repos/Langgraph/submodules/基础设施适配层/overview]] | `infra/llm`（异步非阻塞 `llm_client`）、`infra/event_bus.AsyncEventBus`、`infra/tools`、`infra/vector`、`infra/skills` | [[repos/Langgraph/submodules/基础设施适配层/api-both]] |
| [[repos/Langgraph/submodules/配置与预算治理/overview]] | `BudgetResolution` / `BudgetResolver`、目录配置（`route_catalog.json` / `intent_catalog.json` / `task_type_catalog.json`） | [[repos/Langgraph/submodules/配置与预算治理/api-both]] |
| [[repos/Langgraph/submodules/运行时治理与持久化/overview]] | DAG 检查点（`dag_checkpoint:step_N`）、`@log_execution`、`CulminationTrigger` / 接力信号 | [[repos/Langgraph/submodules/运行时治理与持久化/api-both]] |
| 第三方 | `pydantic` v2（`schemas.plan` / `schemas.planning_events`） | [[repos/Langgraph/resource-analysis]] |

## 相关流程

- 流程候选总清单：[[repos/Langgraph/candidate-flow]]
- 候选流 5「意图识别节点链路」/ 6「路由决策节点链路」/ 7「失败自愈与恢复重放回路」
- 候选流 8「宏观规划与 DAG 并发编排执行」（`PlanAndSolveAgent.run()`）
- 候选流 9「检查点断点恢复与续跑」（`DagTaskDispatcher._restore_state()`）
- 候选流 10「预算两层解析与运行期收紧」（`_apply_phase_one_budget()` → `_apply_phase_two_budget()`）
- 候选流 11「池化通用子代理执行链」（`register_generic_pool_workers()`）
- 观察位 B（记忆工具分发）、观察位 C（反思事件回路）、可选第 13（`TriageEngine.triage()`）

> 上述流程的深挖页在 deep-dive 阶段落盘后回填此处链接。

配套成员页：[[repos/Langgraph/submodules/领域能力组件/api-both]]、[[repos/Langgraph/submodules/领域能力组件/feature-coupling]]、[[repos/Langgraph/submodules/领域能力组件/state-transition]]、[[repos/Langgraph/submodules/领域能力组件/constrains]]、[[repos/Langgraph/submodules/领域能力组件/data-models]]。

相关页面：[[repos/Langgraph/architecture]] · [[repos/Langgraph/constraints]] · [[repos/Langgraph/usecases/长程任务执行与滚动接力]]（仓内场景页；目录 `repos/Langgraph/usecases` 本身不是页面，故指向具体场景）
