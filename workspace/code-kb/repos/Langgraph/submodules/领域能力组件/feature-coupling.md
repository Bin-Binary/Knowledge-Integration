---
title: 领域能力组件 特性耦合
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - components/planning/dispatcher.py:DagTaskDispatcher
  - components/planning/dispatcher.py:DagTaskDispatcher._apply_phase_two_budget()
  - components/planning/dispatcher.py:DagTaskDispatcher._budget_trace()
  - components/planning/step_runner.py:DagStepRunner
  - components/reflection/subscriber.py:on_task_verified_budget_reflection()
  - components/internal_knowledge/__init__.py
  - components/routing/__init__.py
  - config/route_catalog.json
confidence: high
status: active
---

# 特性耦合：领域能力组件

> 本子模块是「业务内容层」，耦合最密集：**规划↔预算↔反思**构成一条数值闭环，**知识引擎↔中间件**构成一条只读召回耦合，**代理池↔基础设施适配层**构成一条执行耦合。

## 耦合关系图

```mermaid
flowchart LR
    PSA["PlanAndSolveAgent.run()"] -->|直接调用| DISP["DagTaskDispatcher"]
    DISP -->|直接调用 update_runtime| SR["DagStepRunner"]
    DISP -->|共享状态 重建 semaphore/relay governor| RELAY["StepRelayGovernor"]
    CFG["配置与预算治理 BudgetResolver"] -->|配置 四层回退数值| DISP
    DISP -->|事件 TaskVerifiedSuccessEvent + BudgetUsageTrace| BUS["基础设施适配层 AsyncEventBus"]
    BUS -->|事件 订阅派发| REFL["reflection.subscriber.on_task_verified_budget_reflection()"]
    REFL -->|直接调用 纯函数| MINE["budget_miner.mine_budget_card()"]
    MINE -->|产物 BudgetCardDraft 只写 debug 候选区| WIKI["配置与预算治理 wiki_card 源"]
    WIKI -->|配置 下一轮 level_0/level_1 卡| CFG
    KB["internal_knowledge 引擎"] -->|协议级耦合 InternalKnowledgeEngineProtocol| MW["图中间件管线 knowledge_rag"]
    BUS -->|事件 on_task_verified_success / on_environment_alert| KBPUMP["internal_knowledge.bus_subscriber"]
    KBPUMP -->|直接调用 采集/整理/存储| KB
    POOL["agents.generic_workers 池"] -->|直接调用 llm/tools| INFRA["基础设施适配层 llm·tools"]
    ROUTER["routing.CatalogRouter"] -->|配置 route_catalog.json 的 target_node| KERNEL["图编排内核 execution 节点解析"]
```

## 耦合的特性

| 特性 | 说明 | 证据 | 置信度 |
|---|---|---|---|
| **预算 → 编排 → 反思 → 预算 的数值闭环** | dispatcher 的 `_budget_trace()` 产出**纯数值** `BudgetUsageTrace` → 事件总线 → 反思 `mine_budget_card()` 挖卡 → 预算卡回到 `20_wiki` 成为下一轮 `level_0/level_1` 来源。**闭环的每一跳都刻意不含 LLM 裁决数值**（D7） | `dispatcher._budget_trace()`、`reflection/__init__.py` docstring | high |
| **相位 2 的「即时重建」** | `_apply_phase_two_budget()` 不修改已有 semaphore 而是**重建** `_semaphore` / `_max_replans` / `_max_step_relays` / `StepRelayGovernor`，并推给 `step_runner.update_runtime()`。任何缓存了旧的并发上限的对象都会与运行期不一致 | `dispatcher.py` | high |
| **`intent` 唯一来源** | 相位 1 的粗键信号**唯一来源**是 `RouteDecision.params['intent']`（D12）；从 state 其它字段猜 intent 会与路由层不一致 | `dispatcher._intent_of()` | high |
| **单步执行下沉** | 文件头注释明文：单步执行已下沉至 `step_runner.py`。dispatcher 的改动**不应**再引入单步执行逻辑 | `dispatcher.py` 头部注释 | high |
| **重规划断点续传** | `_run_dag_batch(..., prior_completed=None)` 用 `completed = dict(prior_completed or {})` 保住已完成步骤，避免重规划后整批重跑 | `dispatcher._run_dag_batch()` | high |
| **反思的注册自发现** | `components/reflection/__init__.py` 末尾 `import components.reflection.subscriber` 是**副作用导入**，删掉它反思就静默停止工作（无报错） | `reflection/__init__.py` | high |
| **知识引擎的双轨异常** | 模型/网络异常透传给全局恢复节点；业务阻断抛 `KnowledgePipelineError`。**把业务阻断包成普通异常会被 recovery 当成系统故障重试** | `internal_knowledge/__init__.py` | high |
| **只读召回的耦合面** | `knowledge_rag` 只调 `fast_retrieve()`（`max_iterations=1`），**不**走采集/整理/存储；写入路径只经事件泵与记忆工具链 | `graphs/middlewares/knowledge_rag.py` | high |
| **`routing` 只有一个导出符号** | `components/routing/__init__.py`（6 行）只导出 `CatalogRouter`；给该包加门面符号要同步改 `__init__`，否则装配层看不到 | `routing/__init__.py` | high |
| **`target_node` 白名单** | `config/route_catalog.json` 的 `target_node` 只有 `general_chat_agent`×2 + `plan_solve_agent`；`incident_triage` 不在其中，故**图不可达** | 本轮 grep 核实 | high |
| **代理池与注册表** | `register_generic_pool_workers()` 必须早于 `AgentResolverProtocol` 首次解析（装配阶段完成），否则解析不到 worker | `components/agents/generic_workers.py` | medium |

## 耦合方式

| 耦合对象 | 耦合方式 | 具体点 | 解耦手段 |
|---|---|---|---|
| 配置与预算治理 | 配置（数值）+ 反向产物 | 预算数值消费；预算卡反向写回 `20_wiki` | 反思只写 debug 候选区，晋升靠三阶段治理（D5） |
| 运行时治理与持久化 | 共享状态（检查点）+ 事件 + 装饰器 | `dag_checkpoint:step_N` 写读；`TaskVerifiedSuccessEvent`；`@log_execution` | 事件走 `AsyncEventBus`；检查点只经 saver 接口 |
| 契约与协议层 | 协议级耦合 | `PlannerProtocol` / `AgentResolverProtocol` / `RuntimeMemoryProtocol` / `BudgetAwarePlannerProtocol` / `InternalKnowledgeEngineProtocol` | 全 Protocol，`components/*/__init__.py` 暴露门面 |
| 基础设施适配层 | 直接调用 | `llm_client`、`AsyncEventBus`、`infra/tools`、`infra/vector`、`infra/skills` | 依赖注入（工厂函数传 client） |
| 图编排内核 | 反向依赖（被挂载） | 节点工厂 `create_*_node()` 把本层适配为 `(state) -> dict` | 内核不认识组件具体类，只经工厂闭包 |
| 图中间件管线 | 协议级耦合（只读） | `fast_retrieve()` / `PipelineEnvelope` / `ResolveProblem` | 中间件只持有 Protocol，不 import 具体引擎 |
| 组件间（规划内部） | 共享状态 | dispatcher ↔ step_runner 共享 `relay_governor` / `max_worker_rounds` | `update_runtime()` 单点同步 |

## 解耦边界与注意

1. **不要在反射/分发路径里裁决数值**：反思组件原则一是**零 LLM 自由度**——数值只能来自纯函数 `mine_budget_card()` 与 `BudgetUsageTrace`，模型只叙述。破坏这条会让预算卡变成不可复现的（`confidence: high`）。
2. **不要让反思直接写 gold/release**：只写 debug 候选区（原则二）（`confidence: high`）。
3. **不要绕过 `update_runtime()` 改单步上限**：相位 2 的实时收紧靠这一条通道（`confidence: high`）。
4. **不要在 `internal_knowledge` 里把业务阻断降级为普通异常**：双轨异常是恢复节点分流的前提（`confidence: high`）。
5. **不要给 `knowledge_rag` 路径加写操作**：它按设计是只读召回（`max_iterations=1`）；写入必须走事件泵或记忆工具链（`confidence: high`）。
6. **不要指望 `incident_triage` 被图调用**：它是库级能力，要接线必须先改 `config/route_catalog.json` 的 `target_node` 并在内核注册解析分支（`confidence: high`）。
7. **删除 `components/reflection/__init__.py` 的副作用 import 会静默失效**：改动该文件务必回归反思订阅（`confidence: high`）。

相关页面：[[repos/Langgraph/submodules/领域能力组件/overview]] · [[repos/Langgraph/submodules/领域能力组件/state-transition]] · [[repos/Langgraph/submodules/领域能力组件/constrains]] · [[repos/Langgraph/constraints]]
