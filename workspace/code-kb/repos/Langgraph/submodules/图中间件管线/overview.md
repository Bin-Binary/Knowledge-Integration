---
title: 图中间件管线
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/submodules/图编排内核
  - Langgraph/submodules/契约与协议层
  - Langgraph/submodules/领域能力组件
  - Langgraph/submodules/运行时治理与持久化
---

# Langgraph / 图中间件管线 子模块概览

> 图中间件管线是 Langgraph 仓的**洋葱 AOP 层**：把上下文守卫、知识召回、人工审批、记忆提交四类横切关注点包在节点外层，换取「横切逻辑不改主图拓扑」。
> 四个中间件都实现同一协议 `GraphMiddlewareProtocol`（`middleware_id` + `__call__(state, next_fn)`），由 `compose_middlewares` 统一异常边界并**显式放行 `GraphInterrupt`**。
> 管线只有两个挂载点：入口（包 intent 节点）与执行前（包 execution 节点）。

## 模块定义

图中间件管线负责实现 Langgraph 仓中**「节点级横切关注点的统一挂载与洋葱执行」**：以 `graphs/middlewares/base.py` 的 `GraphMiddlewareProtocol` 定义中间件契约，以 `graphs/middlewares/__init__.py:compose_middlewares()` 把中间件列表组合成「外层先入、内层后出」的调用链并统一异常边界，由 `context_guard`（入口）、`knowledge_rag` / `route_approval` / `memory_commit`（执行层）四个实现承担具体横切职责。

## 子模块上下文

所属仓与兄弟子模块见 [[repos/Langgraph/overview]]（仓级「模块职责与组织」图中 `MW` 节点即本子模块）。

```mermaid
graph TD
    Parent["Langgraph 仓"] --> Self["本子模块：图中间件管线"]
    Self -->|共享 MasterAgentState + compose_middlewares 挂载| KERNEL["兄弟子模块：图编排内核"]
    Self -->|ContextWindowGuard / MemoryCommitter / HumanApprovalGate Protocol| CONTRACTS["兄弟子模块：契约与协议层"]
    Self -->|knowledge_rag 调 InternalKnowledgeEngine / PipelineEnvelope| DOMAIN["兄弟子模块：领域能力组件"]
    Self -->|@log_execution 切面| RT["兄弟子模块：运行时治理与持久化"]
    GW["兄弟子模块：装配与接入网关"] -->|_build_graph_middlewares 组表| Self
```

- [[repos/Langgraph/submodules/图编排内核/overview]]：本子模块的 `state` 入参与 `next_fn` 均来自主控图（`compose_middlewares(raw_node, middlewares)`）；主图决定挂载点与挂载顺序。
- [[repos/Langgraph/submodules/契约与协议层/overview]]：`ContextWindowGuardProtocol`、`MemoryCommitterProtocol`、`HumanApprovalGateProtocol` 是三个中间件的依赖契约。
- [[repos/Langgraph/submodules/领域能力组件/overview]]：`knowledge_rag` 直接调 `components/internal_knowledge` 的 `InternalKnowledgeEngineProtocol.fast_retrieve()` 与 `PipelineEnvelope` / `ResolveProblem`；`route_approval` 触发的人工审批后，实际重放由执行器完成。
- [[repos/Langgraph/submodules/运行时治理与持久化/overview]]：`@log_execution` 装饰每个中间件（如 `middleware.context_guard`，DEBUG 级）。
- [[repos/Langgraph/submodules/装配与接入网关/overview]]：中间件列表由 `app/container.py:_build_graph_middlewares()` 组装并传入主图编译；`DeferredCheckpointSaver` 决定 `interrupt()` 挂起后能否续跑。

## 模块职责与组织

```mermaid
graph TD
    COMPOSE["管线装配单元 __init__：compose_middlewares 洋葱组合 + 统一异常边界 + GraphInterrupt 显式放行"] --> BASE["管线契约单元 base：GraphMiddlewareProtocol(middleware_id, __call__) + NextNodeFn"]
    COMPOSE --> ENTRY["入口切面 context_guard：上下文窗口守卫，返回 is_terminal 即短路下游"]
    ENTRY --> CORE(("intent_recognition 节点（图编排内核）"))
    COMPOSE --> COMMIT["出口切面 memory_commit：最外层，下游执行完毕后提交会话记忆"]
    COMMIT --> APPROVAL["执行前切面 route_approval：高危节点 interrupt 人工审批门禁"]
    APPROVAL --> RAG["执行前切面 knowledge_rag：最内层，只读召回 + 会话工作记忆 + L3 偏好渲染"]
    RAG --> EXEC(("execution 节点（图编排内核）"))
    BASE --> ENTRY
    BASE --> COMMIT
    BASE --> APPROVAL
    BASE --> RAG
```

| 单元 | 源码 | 承担的职责 |
|---|---|---|
| 管线契约单元 | `graphs/middlewares/base.py` | 定义 `GraphMiddlewareProtocol`（`middleware_id` 属性 + `async __call__(state, next_fn) -> Dict[str, Any]`）与 `NextNodeFn` |
| 管线装配单元 | `graphs/middlewares/__init__.py` | `compose_middlewares(node_fn, middlewares)`：把节点函数包裹成洋葱链，统一异常边界，**显式放行 `GraphInterrupt`**（否则人工审批挂起会被当成异常吞掉） |
| 入口切面 | `graphs/middlewares/context_guard.py` | `ContextGuardMiddleware(guard)`；`middleware_id="context_guard"`；调 `guard.prepare_context(dict(state))` 得增量并合并；若合并后 `is_terminal` 为真则**短路**，不再调 `next_fn` |
| 执行前切面（知识） | `graphs/middlewares/knowledge_rag.py` | `KnowledgeRagMiddleware(engine, max_iterations=1, runtime_memory=None, working_top_k=6)`；组 `PipelineEnvelope` 调 `engine.fast_retrieve()`，叠加会话级工作记忆检索与 L3 偏好渲染，产出 `rag_context` |
| 执行前切面（审批） | `graphs/middlewares/route_approval.py` | `RouteApprovalMiddleware(gate)`；`gate.requires_approval(decision, dict(state))` 为真时调 `interrupt({...HUMAN_APPROVAL_REQUIRED...})`；恢复后用 `gate.verify_approval()` 复核，未通过则置 `is_terminal=True` 并写终止话术 |
| 出口切面 | `graphs/middlewares/memory_commit.py` | `MemoryCommitMiddleware(committer)`；**先调 `next_fn`** 再提交；`failure_context` 非空、或 `is_terminal` 且无 `final_response`、或 `final_response` 为空时**跳过提交** |

## 名词解释

术语全文见 [[repos/Langgraph/glossary]]，此处只列本子模块特有者。

- **洋葱中间件**：`__call__(state, next_fn)` 形态的 AOP 包装，外层中间件在调用 `next_fn` 前做前置逻辑、调用后做后置逻辑；`execution_middlewares` 的列表顺序即**从外到内**。
- **`middleware_id`**：中间件的稳定标识，同时作为失败阶段串后缀出现在 `failed_stage="middleware:<id>"` 中，被主图 `_route_after_recovery` 前缀归一化消费。
- **短路（short-circuit）**：中间件不调 `next_fn` 直接返回（`context_guard` 靠 `is_terminal` 短路；`route_approval` 审批未通过时直接返回终态）。
- **增量 dict 约定**：中间件不必返回完整 state，返回的 dict 会被 `{**上游, **下游}` 合并；因此**同名字段后者覆盖前者**。
- **`GraphInterrupt` 放行**：`compose_middlewares` 的异常边界必须把 `langgraph` 的 `GraphInterrupt` 原样抛出，否则人工审批挂起语义被破坏。
- **L3 偏好渲染**：`knowledge_rag` 把 `user_profile["l3_facts"]` 渲染成「【用户级长期偏好（L3，跨会话生效，规划须优先遵循）】」段落并入 `rag_context`。

## 职责边界

**负责:**

- 横切关注点的统一协议与洋葱执行（`base.py` + `compose_middlewares`）。
- 上下文窗口治理的挂载与短路（`context_guard`）。
- 执行前只读背景召回与 `rag_context` 组装（`knowledge_rag`），含**会话级工作记忆**与 **L3 长期偏好**的拼接。
- 高危节点的人工审批门禁与 `interrupt()` 挂起/复核（`route_approval`）。
- 一轮会话结束时的记忆提交与幂等跳过条件（`memory_commit`）。

**不负责:**

- 主图拓扑、条件边、自愈熔断（由 [[repos/Langgraph/submodules/图编排内核/overview]] 负责，置信度:高）。
- 上下文裁剪算法、记忆存储实现、审批策略判定（分别由 `ContextWindowGuardProtocol` / `MemoryCommitterProtocol` / `HumanApprovalGateProtocol` 的实现方负责，置信度:高）。
- 知识引擎的采集、整理与写入（由 [[repos/Langgraph/submodules/领域能力组件/overview]] 的同构知识引擎负责；本子模块**只做只读召回**，置信度:高）。
- 中间件列表的组装与顺序（由 [[repos/Langgraph/submodules/装配与接入网关/overview]] 的 `_build_graph_middlewares` 负责，置信度:高）。
- 检查点落盘与恢复（由 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 负责，置信度:高）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langgraph`（`interrupt`、`GraphInterrupt`） | 人工审批挂起与恢复语义 | [[repos/Langgraph/api-depend]] |
| 契约与协议层 | `ContextWindowGuardProtocol` / `MemoryCommitterProtocol` / `HumanApprovalGateProtocol` | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| 领域能力组件（内部知识引擎） | `InternalKnowledgeEngineProtocol.fast_retrieve()`、`PipelineEnvelope`、`ResolveProblem` | [[repos/Langgraph/submodules/领域能力组件/overview]] |
| 图编排内核 | `MasterAgentState` 作为 `state` 入参、`next_fn` 作为下游调用 | [[repos/Langgraph/submodules/图编排内核/overview]] |
| 运行时治理与持久化 | `@log_execution` 切面、checkpointer 支撑挂起续跑 | [[repos/Langgraph/submodules/运行时治理与持久化/overview]] |
| 跨边界接口汇总 | 上述 Protocol 的完整签名与依赖清单 | [[repos/Langgraph/api-depend]] |

## 相关流程

- 流程候选总清单：[[repos/Langgraph/candidate-flow]]
- 候选流 4「图级洋葱中间件管线」（入口 `app/container.py:_build_graph_middlewares()`）
- 候选流 2 / 3（主控图单轮与 SSE 流式）：中间件管线在其中的挂入点
- 候选流 12「运行期数据治理与遥测」：`memory_commit` 与 L3 折叠的衔接

> 上述流程的深挖页在 deep-dive 阶段落盘后回填此处链接。

配套成员页：[[repos/Langgraph/submodules/图中间件管线/api-both]]、[[repos/Langgraph/submodules/图中间件管线/feature-coupling]]、[[repos/Langgraph/submodules/图中间件管线/state-transition]]、[[repos/Langgraph/submodules/图中间件管线/constrains]]、[[repos/Langgraph/submodules/图中间件管线/data-models]]。
