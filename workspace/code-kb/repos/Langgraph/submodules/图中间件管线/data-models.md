---
title: 图中间件管线 数据模型
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/middlewares/base.py:GraphMiddlewareProtocol
  - graphs/middlewares/base.py:NextNodeFn
  - graphs/middlewares/context_guard.py:ContextGuardMiddleware
  - graphs/middlewares/knowledge_rag.py:KnowledgeRagMiddleware
  - graphs/middlewares/route_approval.py:RouteApprovalMiddleware
  - graphs/middlewares/memory_commit.py:MemoryCommitMiddleware
confidence: high
status: active
---

# 数据模型：图中间件管线

> 中间件**不定义自己的持久化数据模型**——它处理的是 `MasterAgentState` 的**增量切片**（dict）与几个约定字段。理解本页只需记住一句话：**中间件的输入输出都是「半张 state」，靠 `{**上游, **下游}` 合并。**

## 一、协议侧类型

| 名称 | 定义 | 说明 |
|---|---|---|
| `GraphMiddlewareProtocol` | Protocol：`middleware_id`（只读属性，`str`）+ `async __call__(self, state, next_fn) -> Dict[str, Any]` | 唯一中间件契约 |
| `NextNodeFn` | 可调用类型：`async (state) -> Dict[str, Any]` | 洋葱「下一环」的调用约定；**是否调用它**决定放行或短路 |
| `middleware_id` 取值 | `"context_guard"` / `"knowledge_rag"` / `"route_approval"` / `"memory_commit"` | 同时是 `failed_stage="middleware:<id>"` 的后缀 |

## 二、中间件读写的关键字段（`MasterAgentState` 切片）

| 字段 | 类型 | 读方 | 写方 | 语义 |
|---|---|---|---|---|
| `rag_context` | `str` | 执行节点（拼进提示词） | `knowledge_rag` | 只读召回背景 + 会话工作记忆 + L3 长期偏好 |
| `is_terminal` | `bool` | `context_guard`（短路判据）/ `memory_commit`（跳过判据） | `context_guard` / `route_approval` | 本轮**终止**，不再往下执行 |
| `final_response` | `str` | `memory_commit`（跳过判据） | `route_approval`（审批未通过时写终端话术）/ 执行节点 | 面向用户的最终答复 |
| `failure_context` | 非空即视为失败 | `memory_commit`（跳过判据） | 恢复节点 / 执行节点 | 本轮失败上下文 |
| `user_profile` | 含 `l3_facts` | `knowledge_rag`（渲染 L3 段落） | 记忆/画像装配方 | 跨会话长期偏好，经 profile_view 折叠后注入 |
| `decision` | `RouteDecision` | `route_approval`（`requires_approval(decision, state)`） | 路由节点 | 路由决策（含 `target_node` / `params['intent']`） |
| 守卫增量 | `Dict[str, Any]` | 洋葱下游 | `guard.prepare_context(dict(state))` | 上下文守卫给出的增量（含 `is_terminal` 与裁剪后的上下文） |

### 各中间件的增量出参

| 中间件 | 返回 |
|---|---|
| `ContextGuardMiddleware` | `is_terminal` 为真 → 仅 `{**guard_updates}`（短路）；否则 `{**guard_updates, **downstream}` |
| `KnowledgeRagMiddleware` | `{"rag_context": "..."}` + 下游增量（前置跳过时仅透传下游） |
| `RouteApprovalMiddleware` | 通过 → `next_fn(state)` 结果；未通过 → `{"is_terminal": True, "final_response": "该高危操作未获得人工审批通过，任务已安全终止。"}` |
| `MemoryCommitMiddleware` | `{**exec_updates, **commit_updates}` |

## 三、审批挂起载荷（`interrupt()` payload）

`route_approval` 在 `gate.requires_approval(decision, dict(state))` 为真时调用 `interrupt({... HUMAN_APPROVAL_REQUIRED ...})`：

| 要点 | 说明 |
|---|---|
| 载荷标记 | 含 `HUMAN_APPROVAL_REQUIRED` 常量（事件类型标识） |
| 挂起语义 | 由 `langgraph` 的 `interrupt()` 实现，**依赖 checkpointer** 才能在恢复时找回现场 |
| 对外呈现 | 经 SSE 的 `approval_required` 事件暴露（见 [[repos/Langgraph/api-surface]] / [[repos/Langgraph/human-interfaces]]） |
| 恢复判据 | `gate.verify_approval(merged_state)` 复核；未通过即终态终止 |

## 四、跨层数据契约

| 名称 | 来源层 | 在本子模块的用法 |
|---|---|---|
| `MasterAgentState` | [[repos/Langgraph/submodules/图编排内核/overview]] | 所有中间件的 `state` 入参形态 |
| `ContextWindowGuardProtocol` | [[repos/Langgraph/submodules/契约与协议层/overview]] | `context_guard` 的注入依赖；`prepare_context(dict(state))` |
| `MemoryCommitterProtocol` | 同上 | `memory_commit` 的注入依赖；`commit_turn(dict(merged))` |
| `HumanApprovalGateProtocol` | 同上 | `route_approval` 的注入依赖；`requires_approval()` / `verify_approval()` |
| `PipelineEnvelope` / `ResolveProblem` | [[repos/Langgraph/submodules/领域能力组件/overview]] | `knowledge_rag` 组信封调 `engine.fast_retrieve()` |
| 会话工作记忆 | [[repos/Langgraph/submodules/领域能力组件/overview]] | `runtime_memory.search(scope="working")`，取前 `working_top_k=6` 条 |

## 五、数据流

```mermaid
flowchart LR
    S0["MasterAgentState（进入 intent 节点）"] --> CG["context_guard：prepare_context → guard_updates"]
    CG -->|is_terminal=true| OUT1["短路返回：仅 guard_updates"]
    CG -->|放行| IN["intent_recognition 节点"]
    IN --> EX["execution 节点入口"]
    EX --> MC["memory_commit（最外层，先调 next_fn）"]
    MC --> RA["route_approval：requires_approval → interrupt(HUMAN_APPROVAL_REQUIRED)"]
    RA -->|挂起恢复后 verify_approval 未通过| OUT2["{is_terminal:true, final_response:终止话术}"]
    RA -->|通过| AR["knowledge_rag：PipelineEnvelope → fast_retrieve + 工作记忆(working_top_k=6) + L3 段落 → rag_context"]
    AR --> NODE["execution 节点本体"]
    NODE --> MC2["memory_commit 后置：commit_turn(merged)"]
```

相关页面：[[repos/Langgraph/data-models]] · [[repos/Langgraph/submodules/图中间件管线/state-transition]] · [[repos/Langgraph/submodules/图中间件管线/constrains]]
