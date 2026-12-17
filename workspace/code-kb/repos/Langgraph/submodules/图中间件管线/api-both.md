---
title: 图中间件管线 对外接口
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/middlewares/base.py:GraphMiddlewareProtocol
  - graphs/middlewares/base.py:NextNodeFn
  - graphs/middlewares/__init__.py:compose_middlewares()
  - graphs/middlewares/context_guard.py:ContextGuardMiddleware
  - graphs/middlewares/knowledge_rag.py:KnowledgeRagMiddleware
  - graphs/middlewares/route_approval.py:RouteApprovalMiddleware
  - graphs/middlewares/memory_commit.py:MemoryCommitMiddleware
confidence: high
status: active
---

# 接口：图中间件管线

> 对外只暴露一个协议、一个组合函数和四个中间件实现类：**只要实现 `middleware_id` + `__call__(state, next_fn)`，就能插进洋葱链**。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `GraphMiddlewareProtocol` | Protocol：`middleware_id`（只读属性，`str`）+ `async __call__(self, state, next_fn) -> Dict[str, Any]` | 中间件唯一契约；`state` 为 `MasterAgentState`，`next_fn` 为下游（中间件或节点） | `state: MasterAgentState`、`next_fn: NextNodeFn` | 增量 dict（与下游结果合并） | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `NextNodeFn` | 可调用类型：`async (state) -> Dict[str, Any]` | 洋葱内「下一环」的调用约定；中间件通过是否调用它来决定放行或短路 | 合并后的 state | 下游增量 dict | [[repos/Langgraph/submodules/图编排内核/api-both]] |
| `compose_middlewares()` | `compose_middlewares(node_fn, middlewares)` → 同形态 async 节点函数 | 按列表顺序（外层在前）把中间件包裹到节点函数上；**统一异常边界并显式放行 `GraphInterrupt`** | 原始节点函数 + 中间件序列（可为空） | async 节点函数（可直接注册进主图） | [[repos/Langgraph/submodules/图编排内核/api-both]] |
| `ContextGuardMiddleware()` | `ContextGuardMiddleware(guard)`；`middleware_id="context_guard"` | 前置调 `guard.prepare_context(dict(state))` 得守卫增量并合并；合并后 `is_terminal` 为真则**短路返回**，否则 `await next_fn(merged)` 后 `{**guard_updates, **downstream}` | `ContextWindowGuardProtocol` 实现 | 守卫增量 + 下游增量（含短路分支） | [[repos/Langgraph/api-depend]] |
| `KnowledgeRagMiddleware()` | `KnowledgeRagMiddleware(engine, max_iterations=1, runtime_memory=None, working_top_k=6)`；`middleware_id="knowledge_rag"` | 执行前只读召回：`engine.fast_retrieve(PipelineEnvelope(...))` → `rag_text`；叠加 `runtime_memory.search(scope="working")` 与 L3 偏好渲染 → `rag_context`；随后 `next_fn(state)` | `InternalKnowledgeEngineProtocol` 实现 + 可选 `runtime_memory` | `{"rag_context": "..."}` + 下游增量（跳过时仅透传下游） | [[repos/Langgraph/submodules/领域能力组件/overview]] |
| `RouteApprovalMiddleware()` | `RouteApprovalMiddleware(gate)`；`middleware_id="route_approval"` | `gate.requires_approval(decision, dict(state))` 为真 → `interrupt({...HUMAN_APPROVAL_REQUIRED...})`；恢复后 `gate.verify_approval(merged_state)` 复核 | `HumanApprovalGateProtocol` 实现 | 通过 → `next_fn(state)` 结果；未通过 → `{"is_terminal": True, "final_response": "该高危操作未获得人工审批通过，任务已安全终止。"}` | [[repos/Langgraph/api-depend]] |
| `MemoryCommitMiddleware()` | `MemoryCommitMiddleware(committer)`；`middleware_id="memory_commit"` | 出口切面：先 `exec_updates = await next_fn(state)`，合并后按跳过条件决定是否 `committer.commit_turn(dict(merged))` | `MemoryCommitterProtocol` 实现 | `{**exec_updates, **commit_updates}` | [[repos/Langgraph/api-depend]] |

> **线程/重入约束**：四个中间件都是无状态对象（依赖在构造期注入、每轮只读），可在同一进程内被两张图（`graph` / `streaming_graph`）共享；`route_approval` 的挂起语义依赖 `langgraph` 的 `interrupt()` 与 checkpointer，**不是线程级阻塞**。细节归 [[repos/Langgraph/submodules/图中间件管线/constrains]]。

## 调用方

**本仓调用方:**

- [[repos/Langgraph/submodules/装配与接入网关/overview]]：`app/container.py:_build_graph_middlewares()` 组装两个列表——`entry_mws=[ContextGuardMiddleware]`（guard 非空时）与 `exec_mws=[MemoryCommitMiddleware, RouteApprovalMiddleware, KnowledgeRagMiddleware]`（**列表顺序即外→内**），交给 `build_master_agent_graph(entry_middlewares=..., execution_middlewares=...)`。
- [[repos/Langgraph/submodules/图编排内核/overview]]：`compose_middlewares(raw_intent_node, entry_middlewares)` 与 `compose_middlewares(raw_execution_node, execution_middlewares)` 是唯一挂载动作；routing / recovery 节点不挂中间件。
- [[repos/Langgraph/candidate-flow]] 候选流 4「图级洋葱中间件管线」为主要流程载体；候选流 2/3 为运行期消费方。

**跨仓调用方:** 无。中间件不经 HTTP 暴露；人工审批事件的对外呈现经 [[repos/Langgraph/api-surface]] 的 SSE `approval_required` 事件。
