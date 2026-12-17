---
title: 图中间件管线 特性耦合
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/middlewares/context_guard.py:ContextGuardMiddleware
  - graphs/middlewares/knowledge_rag.py:KnowledgeRagMiddleware
  - graphs/middlewares/route_approval.py:RouteApprovalMiddleware
  - graphs/middlewares/memory_commit.py:MemoryCommitMiddleware
  - app/container.py:_build_graph_middlewares()
  - graphs/master_graph.py:build_master_agent_graph()
confidence: high
status: active
---

# 特性耦合：图中间件管线

> 本子模块的耦合几乎全部是**隐式耦合**：四个中间件互不调用，却通过「共享同一份 state」「依赖列表顺序」「依赖字段名约定」强耦合；顺序或字段名一改，行为静默改变而不报错。

## 耦合关系图

```mermaid
flowchart LR
    B([本子模块：图中间件管线])
    F1[图编排内核]
    F2[领域能力组件：同构知识引擎]
    F3[装配与接入网关]
    F4[运行时治理与持久化]
    F5[契约与协议层]
    B -- 共享状态 MasterAgentState 增量 dict --> F1
    F1 -- 直接调用 compose_middlewares 挂载 --> B
    B -- 直接调用 fast_retrieve / 读 PipelineEnvelope --> F2
    F3 -- 配置：中间件列表与顺序 --> B
    B -- 事件/挂起 interrupt + checkpointer --> F4
    B -- 协议级耦合：三个 Gate/Committer/Guard Protocol --> F5
```

## 耦合的特性

- **对象**：[[repos/Langgraph/submodules/图编排内核/overview]]
  - **耦合点**：共享 `MasterAgentState`；`context_guard` 读 `messages`/窗口指标并写回守卫增量；`knowledge_rag` 读 `trace_id`/`session_id`/`route_decision`/`intent_result` 并写 `rag_context`；`route_approval` 读 `route_decision.params`；`memory_commit` 读 `failure_context`/`is_terminal`/`final_response`。
  - **耦合点 2（时序耦合）**：`context_guard` 短路依据 `is_terminal`，与主图条件边判据**共用同一字段语义**——中间件置终态，主图就不再往下走；`memory_commit` 的跳过条件也读 `is_terminal`。三处对 `is_terminal` 的理解必须一致。
- **对象**：[[repos/Langgraph/submodules/领域能力组件/overview]]
  - **耦合点**：`knowledge_rag` 直接构造 `PipelineEnvelope(trace_id, max_iterations, problem_resolution=ResolveProblem(problem_id=f"read_{trace_id}", ...))` 并调 `engine.fast_retrieve()`；召回文本取自 `resultant_situation` 或 `resolutions[].content`（多段以 `\n\n---\n\n` 拼接）。**这是「知识读写分离」的落地约束：中间件只允许只读召回，不得触发 `deep_learn`**。
  - **耦合点 2**：跳过条件是硬编码字符串 `decision.target_node == "knowledge_agent"` —— 执行器标识改名即静默失效（该执行器名在 SPEC 漂移清单中亦被提及，见 [[repos/Langgraph/constraints]]）。
- **对象**：[[repos/Langgraph/submodules/装配与接入网关/overview]]
  - **耦合点**：`_build_graph_middlewares()` 决定**列表顺序**：`exec_mws = [MemoryCommit, RouteApproval, KnowledgeRag]`，即 memory_commit 最外、knowledge_rag 最内。这与「知识召回要在审批前、记忆提交要在执行后」的语义直接绑定。
  - **耦合点 2（已知缺陷）**：`_build_graph_middlewares` 只定义 4 个形参，却被 `assemble_master_graph` / `assemble_dual_graphs` 以 `memory_recall_top_k=...` 关键字调用 → 按当前源码抛 `TypeError`（详见 [[repos/Langgraph/submodules/图中间件管线/constrains]]）。
- **对象**：[[repos/Langgraph/submodules/运行时治理与持久化/overview]]
  - **耦合点**：`route_approval` 的 `interrupt()` 依赖 checkpointer 才能挂起/续跑；`compose_middlewares` 必须放行 `GraphInterrupt`。checkpointer 由外部以 `DeferredCheckpointSaver` 延迟绑定，绑定失败则审批门禁无法恢复。
  - **耦合点 2**：`@log_execution("middleware.<id>")` 把 `middleware_id` 写进日志切面名——与主图 `failed_stage="middleware:<id>"` 的归一化规则同源。
- **对象**：[[repos/Langgraph/submodules/契约与协议层/overview]]
  - **耦合点**：协议级耦合。三个 Protocol（Guard/Committer/Gate）的签名决定中间件能否工作；`route_approval` 写回的 `human_approval_payload` 字段名是**挂起—恢复两侧共享的隐式协议**，两处不一致即审批永远无法通过。

## 耦合方式

| 耦合机制 | 方向 | 说明 |
|---|---|---|
| 共享状态 | 双向 | 中间件之间不直接调用，全靠同一份 state 的字段约定（`rag_context`、`human_approval_payload`、`is_terminal`、`failure_context`）传递信息 |
| 时序（列表顺序） | 配置方 → 运行时（单向） | 列表顺序 = 洋葱内外层；顺序错误不会报错，只会让语义错位（如审批早于召回） |
| 直接调用 | 本子模块 → 知识引擎 / 各 Protocol 实现（单向） | 构造期注入，无运行期查找 |
| 事件/挂起 | 本子模块 ↔ `langgraph.interrupt` + checkpointer（双向） | 挂起写 payload、恢复读 payload；依赖外部 checkpointer 才有续跑 |
| 配置 | 装配层 → 本子模块（单向） | `working_top_k=6` 默认值 vs `budget.defaults.memory_recall_top_k` 来自配置；两者未打通是当前实际缺陷 |
| 协议级耦合 | 契约层 ↔ 本子模块（双向） | `human_approval_payload` 字段、`failed_stage="middleware:*"` 前缀、`middleware_id` 命名 |

## 解耦边界与注意

- **牵连点**：改 `middleware_id` → 同步 `@log_execution` 切面名、`failed_stage="middleware:<id>"`、主图 `_route_after_recovery` 的前缀归一化表（`middleware:knowledge_rag` / `middleware:route_approval` / `middleware:memory_commit` 映射到 EXECUTION，其余 `middleware:*` 兜底到 INTENT）。漏改 → 自愈后重放目标错误。
- **牵连点**：改 `exec_mws` 顺序 → `memory_commit` 必须在最外（否则提交时拿不到下游终态），`knowledge_rag` 必须在 `route_approval` 之内层（否则被拒的请求也白召回）。**顺序即语义，无编译期校验**。
- **同步检查**：新增中间件必须①实现 `GraphMiddlewareProtocol`、②在 `state` 上只做增量写、③失败阶段用 `middleware:<id>` 前缀、④不吞 `GraphInterrupt`。
- **同步检查**：`human_approval_payload` 的写入方（`route_approval`）与读取方（`HumanApprovalGateProtocol.verify_approval` 实现）必须同步改；该字段不在 `MasterAgentState` 的类型声明主链路上，漏改不报错。
- **同步检查（已知缺陷，必须一起修）**：`_build_graph_middlewares` 形参与调用点的关键字参数不一致（缺 `memory_recall_top_k` 形参）→ 要么补形参并透传给 `KnowledgeRagMiddleware(working_top_k=...)`，要么删掉调用点的关键字参数。**否则整图装配即崩**。
- **红线**：中间件不得直接 import `components/**` 的具体实现类（只允许 Protocol 与 schema）；`knowledge_rag` 现状只 import `components.internal_knowledge` 的 Protocol 与 `PipelineEnvelope`/`ResolveProblem` 数据契约（**置信度:高**）。
