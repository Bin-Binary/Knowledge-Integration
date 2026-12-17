---
title: 图中间件管线 状态迁移
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/middlewares/__init__.py:compose_middlewares()
  - graphs/middlewares/context_guard.py:ContextGuardMiddleware
  - graphs/middlewares/route_approval.py:RouteApprovalMiddleware
  - graphs/middlewares/memory_commit.py:MemoryCommitMiddleware
  - graphs/middlewares/knowledge_rag.py:KnowledgeRagMiddleware
confidence: high
status: active
---

# 状态迁移：图中间件管线

> 本子模块的对象状态机是**「一轮对话在洋葱链上的推进状态」**：以 `is_terminal` / `final_response` / `failure_context` 三个 flag 的组合为状态，以「是否调用 `next_fn`」为迁移动作。审批挂起是其中唯一会**跨进程暂停**的迁移。

## 状态定义（flag 组合）

| 状态 | `is_terminal` | `final_response` | `failure_context` | 语义 |
|---|---|---|---|---|
| `MID_CHAIN`（链中推进） | `false` | 空 | 空 | 正常推进，继续调 `next_fn` |
| `GUARD_TERMINAL`（守卫终止） | `true` | 空 | 空 | `context_guard` 短路，下游不执行 |
| `AWAITING_APPROVAL`（待人工审批） | `false` | 空 | 空 | 洋葱**暂停在 `route_approval`**，已 `interrupt()` 挂起 |
| `APPROVAL_REJECTED`（审批未通过） | `true` | 非空（终止话术） | 空 | 终态终止，不提交记忆 |
| `EXEC_FAILED`（执行失败） | 不定 | 不定 | **非空** | `memory_commit` 跳过提交 |
| `DONE`（正常完成） | 不定 | **非空** | 空 | 提交记忆后结束 |

### 合法 / 非法组合

| 组合 | 合法? | 说明 |
|---|---|---|
| `is_terminal=true` + `final_response` 非空 | ✅ 合法 | 明确的终态答复（如审批拒绝） |
| `is_terminal=true` + `final_response` 空 | ⚠️ 合法但**不提交记忆** | `memory_commit` 的第二跳过条件；需排查为何置了终态却没写答复 |
| `is_terminal=false` + `failure_context` 非空 | ✅ 合法 | 失败但未终止（交由 recovery 处理）；不提交记忆 |
| `failure_context` 非空 + `final_response` 非空 | ⚠️ 可疑 | 失败却给了答复；仍按第一跳过条件**不提交记忆** |
| `AWAITING_APPROVAL` 时已产生 `final_response` | ❌ 非法 | 挂起态下下游未执行，不可能有答复 |
| `MID_CHAIN` 时 `rag_context` 已含执行结果 | ❌ 非法 | `knowledge_rag` 只读召回；执行结果不得出现在召回段 |

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> MID_CHAIN: 进入入口挂载点（intent_recognition）
    MID_CHAIN --> GUARD_TERMINAL: guard.prepare_context 增量中 is_terminal=true（短路，不调 next_fn）
    MID_CHAIN --> MID_CHAIN: 守卫放行 → intent_recognition 节点产增量 {**guard_updates, **downstream}
    MID_CHAIN --> AWAITING_APPROVAL: gate.requires_approval(decision,state) 为真 → interrupt(HUMAN_APPROVAL_REQUIRED)
    AWAITING_APPROVAL --> APPROVAL_REJECTED: 恢复后 verify_approval 未通过 → is_terminal=true + 终止话术
    AWAITING_APPROVAL --> MID_CHAIN: 恢复后 verify_approval 通过 → 继续
    MID_CHAIN --> DONE: execution 节点成功 → final_response 非空 → memory_commit 提交
    MID_CHAIN --> EXEC_FAILED: 执行抛错 → failure_context 非空 → memory_commit 跳过
    GUARD_TERMINAL --> [*]
    APPROVAL_REJECTED --> [*]
    DONE --> [*]: 标记「已提交／已拒绝」防止重复提交
    EXEC_FAILED --> [*]
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作 |
|---|---|---|---|
| `MID_CHAIN` | `GUARD_TERMINAL` | `guard.prepare_context(dict(state))` 的增量使合并后 `is_terminal` 为真 | **不调 `next_fn`**，直接返回 `{**guard_updates}` |
| `MID_CHAIN` | `MID_CHAIN` | `is_terminal` 为假 | `await next_fn(merged)`，返回 `{**guard_updates, **downstream}` |
| `MID_CHAIN` | `AWAITING_APPROVAL` | `gate.requires_approval(decision, dict(state))` 为真 | `interrupt({...HUMAN_APPROVAL_REQUIRED...})`；依赖 checkpointer 保存挂起点 |
| `AWAITING_APPROVAL` | `APPROVAL_REJECTED` | `gate.verify_approval(merged_state)` 返回未通过 | 返回 `{is_terminal: True, final_response: "该高危操作未获得人工审批通过，任务已安全终止。"}` |
| `AWAITING_APPROVAL` | `MID_CHAIN` | `verify_approval` 通过 | `await next_fn(state)` 继续洋葱 |
| `MID_CHAIN` | `DONE` | 执行节点成功且 `final_response` 非空、`failure_context` 空 | `memory_commit` 后置调 `committer.commit_turn(dict(merged))`，返回 `{**exec_updates, **commit_updates}` |
| `MID_CHAIN` | `EXEC_FAILED` | `next_fn` 产出非空 `failure_context` | `memory_commit` **跳过** `commit_turn`，仅返回执行增量 |
| 任意 | 异常路径 | 中间件抛普通异常 | `compose_middlewares` 的异常边界统一处理；**`GraphInterrupt` 原样抛出**（M1） |

## 迁移优先级与冲突

1. **`GraphInterrupt` 放行 > 异常边界**：`compose_middlewares` 必须先判 `GraphInterrupt` 并原样抛出，否则审批挂起会退化为「异常」而被当成失败（M1、M10）。
2. **`is_terminal` 短路 > 调 `next_fn`**：`context_guard` 一旦合出 `is_terminal=true` 立即返回，下游（含审批与召回）整体不执行。
3. **跳过提交 > 提交**：`memory_commit` 的三条跳过条件任意一条命中即不提交（M5）；因此「失败」「拒绝」「空答复」三类轮次都不写长期记忆。
4. **顺序即语义（外→内）**：`memory_commit` 最外（负责后置提交）、`route_approval` 居中（决定是否放行到召回与执行）、`knowledge_rag` 最内（离执行最近）。顺序颠倒会改变「跳过提交」与「审批前置」的判据时序（M3）。
5. **挂起点冲突**：`AWAITING_APPROVAL` 与进程重启并存时，恢复依赖 checkpointer 的 `thread_id`；用 `memory` 后端则挂起态丢失 → 本轮变成未完成（M9）。
6. **同名字段覆盖冲突**：中间件返回增量按 `{**上游, **下游}` 合并且**后者覆盖前者**；若上游已写 `final_response` 而下游也写，后者胜出（M7）。
7. **`routing` / `recovery` 不挂中间件**：这两个节点的状态迁移不经过本文的 flag 组合表，属内核直接管辖（M12）。

相关页面：[[repos/Langgraph/submodules/图中间件管线/overview]] · [[repos/Langgraph/submodules/图中间件管线/data-models]] · [[repos/Langgraph/submodules/图中间件管线/constrains]] · [[repos/Langgraph/submodules/图中间件管线/api-both]]
