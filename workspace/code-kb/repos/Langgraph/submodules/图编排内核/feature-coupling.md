---
title: 图编排内核 特性耦合
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/master_graph.py:build_master_agent_graph()
  - graphs/state.py:MasterAgentState
  - graphs/execution_graph.py:create_execution_node()
  - graphs/recovery_graph.py:create_recovery_node()
  - app/container.py:assemble_master_graph()
  - app/assembly/stages/05_planning_pipe.py:assemble_planning_pipeline()
confidence: high
status: active
---

# 特性耦合：图编排内核

> 图编排内核与外界**只共享两样东西：状态契约 `MasterAgentState` 与节点名常量**；耦合几乎全部是「编译期按形参名注入」的隐性耦合——形参名即协议，改名即静默断裂。

## 耦合关系图

```mermaid
flowchart LR
    B([图编排内核])
    F1[图中间件管线]
    F2[装配与接入网关]
    F3[配置与预算治理]
    F4[领域能力组件]
    F5[契约与协议层]
    F6[运行时治理与持久化]
    B -- 共享状态 MasterAgentState 增量 dict --> F1
    F1 -- 直接调用 next_fn 内联下游节点 --> B
    F2 -- 直接调用 build_master_agent_graph kwargs 注入 --> B
    F3 -- 配置 max_recovery_attempts / route_catalog --> B
    B -- 按 target_node 分派执行器 --> F4
    F5 -- 协议级耦合 Protocol 形参类型 --> B
    B -- 装饰器切面 @log_execution --> F6
```

## 耦合的特性

- **对象**：[[repos/Langgraph/submodules/图中间件管线/overview]]
  - **耦合点**：共享 `MasterAgentState`；中间件返回「增量 dict」，由 `compose_middlewares` 与节点返回值合并；入口切面短路依据是同一份 `is_terminal` 字段（`context_guard` 一旦置 `is_terminal=True` 即跳过下游节点与后续合并）。中间件感知下游失败的方式是读合并后的 `failure_context`（`memory_commit` 正是据此跳过提交）。
- **对象**：[[repos/Langgraph/submodules/装配与接入网关/overview]]
  - **耦合点**：`build_master_agent_graph(**services["base_graph_deps"], entry_middlewares=..., execution_middlewares=..., checkpointer=..., max_recovery_attempts=...)` —— **按关键字名绑定**。`base_graph_deps` 必须恰好提供 `intent_recognizer` / `router` / `agent_resolver` / `recovery_manager` / `map_exception` 五个键，任一缺失或多出即 `TypeError`，编译期立即崩。
  - **耦合点 2**：`assemble_dual_graphs` 用同一份依赖编译两张图，两张图**共享同一批 Protocol 实现对象**（同一 `agent_registry`、同一 `recovery_manager` 实例），因此实现侧若持有可变状态，两张图会互相影响。
- **对象**：[[repos/Langgraph/submodules/配置与预算治理/overview]]
  - **耦合点**：`max_recovery_attempts` 取自 `budget.defaults.max_recovery_attempts`，覆盖本子模块的 `DEFAULT_MAX_RECOVERY_ATTEMPTS` 常量；`config/route_catalog.json` 的 `target_node` 取值必须在执行器注册表 active 集合内（05 装配阶段启动校验，缺失即 `raise ValueError`），因此**路由目录与本子模块的分派语义强绑定**。
- **对象**：[[repos/Langgraph/submodules/领域能力组件/overview]]
  - **耦合点**：执行节点经 `resolver.get(decision.target_node)` 取执行器，并按 `agent.run(context, decision)` / `agent.stream(context, decision)` 两种协议调用；流式节点还依赖执行器产出三类 item（`AgentToken` / `AgentStep` / `AgentResponse`）的**顺序与类型约定**。
- **对象**：[[repos/Langgraph/submodules/契约与协议层/overview]]
  - **耦合点**：协议级耦合。节点工厂的形参类型即 Protocol（`IntentRecognizerProtocol` 等），返回值必须能被 `MasterAgentState` 字段容纳；`DEFAULT_STAGE_RESTORE_MAP` 把 `intent_result` / `route_decision` 两个 state key 与 `IntentResult` / `RouteDecision` 两个 schema 类名硬绑定。
- **对象**：[[repos/Langgraph/submodules/运行时治理与持久化/overview]]
  - **耦合点**：`@log_execution("build_master_agent_graph")` 等装饰器切面；`checkpointer` 由外部注入，注入的是延迟绑定代理 `DeferredCheckpointSaver` 时，图不重编译。

## 耦合方式

| 耦合机制 | 方向 | 说明 |
|---|---|---|
| 共享状态 | 双向（内核颁布契约，中间件读写同一份 state） | `MasterAgentState` 是全仓最热共享结构；无锁，靠 LangGraph superstep 串行性保证一致 |
| 直接调用 | 装配层 → 内核（单向） | 编译期 kwargs 注入，形参名即契约 |
| 直接调用 | 内核 → 领域组件（单向） | 运行期按 `target_node` 查表分派 |
| 配置 | 配置层 → 内核（单向） | `max_recovery_attempts`、`route_catalog` 启动校验 |
| 协议级耦合 | 契约层 ↔ 内核（双向约束） | Protocol 形参类型 + state key ↔ schema 类名映射表 |
| 事件/回调 | 无 | 本子模块不订阅事件总线；进入自愈是条件边判定，不是事件回调（**置信度:中**，依据：`graphs/**` 未见 event_bus 依赖） |

## 解耦边界与注意

- **牵连点**：改动 `MasterAgentState` 字段名 → 同时波及全部中间件、领域执行器读写的 state key、以及 `_route_after_*` 判据；漏改即「条件边永远读不到值 → 静默走错分支」。
- **牵连点**：改动 `build_master_agent_graph()` 形参名或增删形参 → 必须同步 `app/assembly/stages/05_planning_pipe.py` 的 `base_graph_deps` 键名与 `app/container.py` 两处调用。**已知同类风险已实际发生**：`_build_graph_middlewares` 只定义 4 个形参，却被传入 `memory_recall_top_k=`，按当前源码将抛 `TypeError`（详见 [[repos/Langgraph/submodules/图中间件管线/constrains]]）。
- **同步检查**：改动 `_route_after_recovery` 的失败阶段前缀归一化规则 → 必须同步检查所有写入 `failure_context.failed_stage` 的地方：节点异常（`intent_recognition` / `routing`）、执行节点（`agent_execution:{target_node}`）、以及中间件（`middleware:knowledge_rag` / `middleware:route_approval` / `middleware:memory_commit`）。新增中间件若不遵守 `middleware:*` 前缀约定，会落到「其它 `middleware:*` → INTENT」的兜底分支，重放跳转错误。
- **同步检查**：改动执行器流式 item 类型 → 必须同步 `create_streaming_execution_node` 的分发分支与 `api/server.py` 的 SSE 事件泵（`token` / `step` / `done` / `error`）。
- **同步检查**：`assemble_dual_graphs` 共享同一批 Protocol 实现对象，**不得**在其中放入每轮会话的可变状态（应为无状态或按 `session_id` 索引）。
- **解耦红线**：本子模块不得 import `components/**` 具体实现类（只允许经 Protocol 注入），否则组合根 DIP 失效 —— 现状核对：`graphs/**` 只 import `protocols` / `schemas` / `infra`（**置信度:高**）。
