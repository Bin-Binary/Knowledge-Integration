---
title: 图编排内核 状态迁移
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - graphs/master_graph.py:build_master_agent_graph()
  - graphs/state.py:MasterAgentState
  - graphs/recovery_graph.py:create_recovery_node()
  - graphs/recovery_graph.py:wrap_recovery_node()
  - graphs/execution_graph.py:_pack_execution_updates()
  - graphs/execution_graph.py:_handle_execution_error()
confidence: high
status: active
---

# 状态迁移规则：图编排内核

> 主控图没有单一的状态枚举字段，**一轮会话的状态由 `failure_context` / `recovery_outcome` / `is_terminal` / `_recovery_attempts` 四个 flag 的组合决定**，条件边判据直接对这些组合取值裁决下一跳。

## 状态定义

**对象**：`MasterAgentState`（一轮会话的图状态，源码无状态枚举，实为多 flag 组合状态机）

| flag 组合 | 语义 | 是否合法 |
|---|---|---|
| `failure_context=None, recovery_outcome=None, is_terminal=False` | 主链正常推进中（**初态**，由 `_prepare_turn` 构造 initial_state） | 合法 |
| `failure_context≠None, is_terminal=False` | 异常待自愈，条件边把控制权交给 `recovery_node` | 合法 |
| `failure_context=None, recovery_outcome.is_recovered=True, recovered_data≠None` | 自愈成功且已还原，按 `_last_failed_node` 推进或重放 | 合法（过渡态） |
| `failure_context=None, recovery_outcome.is_recovered=True` 但 `recovered_data` 类型不匹配 | 自愈「看似成功但类型不符」 | 合法输入、**被防御**：兜底话术「系统内部状态还原异常」+ `is_terminal=True` |
| `failure_context≠None, recovery_outcome.is_recovered=False, is_terminal=True` | 熔断终态，`final_response` 为 `outcome.fallback_message` 或「请稍后再试」 | 合法（**终态**） |
| `failure_context=None, is_terminal=True, final_response` 非空 | 正常终态 | 合法（**终态**） |
| `failure_context=None, is_terminal=True, final_response` 为空 | 无回复终止（`memory_commit` 明确跳过此情形） | 合法但语义异常 |
| `failure_context=None, recovery_outcome.is_recovered=True, is_terminal=True` | 自愈成功却同时置终态 | 可达（入口中间件可前置置 `is_terminal=True`），语义矛盾（**置信度:中**） |
| `_recovery_attempts` 只增不减 | 计数器 | 合法 |

**对象**：`_last_failed_node`（失败位置标记，取值域为失败阶段串）

| 取值 | 归一化后的重放目标 | 是否合法 |
|---|---|---|
| `intent_recognition` | INTENT | 合法 |
| `routing` | ROUTING | 合法 |
| `agent_execution:{target_node}` | EXECUTION | 合法 |
| `middleware:knowledge_rag` / `middleware:route_approval` / `middleware:memory_commit` | EXECUTION | 合法 |
| 其它 `middleware:*` | INTENT（兜底分支） | 合法但为重放兜底语义 |

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> Running: _prepare_turn 构造 initial_state
    Running --> Running: 节点成功 → 清 failure_context / recovery_outcome
    Running --> Failed: 节点抛异常 → map_exception 写 failure_context
    Failed --> Recovering: 条件边判 failure_context is not None
    Recovering --> Running: is_recovered 且 recovered_data 类型匹配 → 回填并清 failure_context
    Recovering --> Replay: 情况 B → 重放 _last_failed_node
    Replay --> Running: 重放节点成功
    Recovering --> TerminalFail: 未恢复 / 类型不匹配 / 达到 max_attempts 熔断
    Running --> TerminalOK: is_terminal=True 且 final_response 非空
    TerminalOK --> [*]
    TerminalFail --> [*]
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| `failure_context=None, is_terminal=False, recovery_outcome=None` | `intent_result` 已填充 | `intent_recognition_node` 成功；空输入时跳过识别 | 写 `intent_result`；**显式清 `failure_context` 与 `recovery_outcome`** |
| 主链冻结态 | `failure_context≠None, is_terminal=False` | 任一节点抛异常 → `map_exception(exc, trace_id, failed_stage=..., target_schema_name=..., retry_count=state['_recovery_attempts'])` | 写 `failure_context`；不写 `final_response` |
| `failure_context≠None` | `recovery_node` 执行 | 条件边 `_route_after_intent/_routing/_execution` 判 `failure_context is not None` | 控制权转入自愈节点 |
| `failure_context≠None` | 自愈成功态 | `outcome=await recovery_manager.handle_failure(failure_ctx)`；`is_recovered` 且 `recovered_data` 类型匹配 `DEFAULT_STAGE_RESTORE_MAP` 目标 schema | 回填 `intent_result` 或 `route_decision`；清 `failure_context`；`is_terminal=False`；写 `recovery_outcome`；`_recovery_attempts` 递增、`_last_failed_node=failure_ctx.failed_stage` |
| 自愈成功态 | `is_terminal=True` 终态 | `recovered_data` 类型不匹配映射表 | `final_response="系统内部状态还原异常…"`（兜底话术）+ 追加 `AIMessage` |
| `failure_context≠None` | `is_terminal=True` 终态 | `is_recovered=False` 或 `_recovery_attempts ≥ max_attempts`（`wrap_recovery_node` 熔断） | `final_response=outcome.fallback_message` 或「请稍后再试」；追加 `AIMessage` |
| 自愈成功态 | INTENT / ROUTING / EXECUTION | `_route_after_recovery` 判 `outcome` 未恢复或 `is_terminal` → END；否则按 `_last_failed_node` 前缀归一化 + 情况 A/B 裁决 | 情况 A（推进）：`recovered_data is not None` 且失败在 `intent_recognition` → 直进 ROUTING；失败在 `routing` → 直进 EXECUTION。情况 B（重放）：回到原故障节点 |
| 任一 `is_terminal=True` 组合 | END | 条件边判 `is_terminal` | 图终止；下一跳为 END（终态不可迁出） |
| 非法迁移：`failure_context≠None` 被无条件丢弃 | — | 任何绕过 `map_exception` 的自定义异常吞噬 | 无防御会静默落到 END（`final_response` 为空）→ 必须经 `map_exception` 翻译（约束见 [[repos/Langgraph/submodules/图编排内核/constrains]]） |

### 重放目标裁决矩阵（`_route_after_recovery`）

| 失败位置（`_last_failed_node`） | 自愈已还原数据 | 下一跳 |
|---|---|---|
| `intent_recognition` | 有 | ROUTING（情况 A 推进，不再重跑意图） |
| `routing` | 有 | EXECUTION（情况 A 推进） |
| 其它（含 `agent_execution:*`、`middleware:*`） | 有 | 重放原故障节点（情况 B） |
| 任意 | 无（仅恢复环境） | 重放 `_last_failed_node` |
| 任意 | 任意 + `is_terminal=True` | END |

## 迁移优先级与冲突

- **优先级**：条件边判据中「`failure_context is not None` → 自愈」与「`is_terminal` → END」并列；自愈判定先行，避免带着未处理的失败直接收口（依据 `_route_after_intent/_routing/_execution` 判据描述顺序推断，**置信度:中**）。
- **互斥**：LangGraph 按 superstep 串行执行单条分支，**本子模块无锁、无并发迁移竞争**；同一轮会话的所有状态迁移都在同一 `thread_id` 的串行序列内。
- **终态**：`is_terminal=True` 是硬终态——进入后条件边一律判向 END，图内**不可迁出**；若需重新来过，须由调用方发起新一轮会话（新 `initial_state`）。断点续跑的恢复能力不依赖状态迁移，而依赖 `checkpointer` 与 `thread_id=session_id`（详见 [[repos/Langgraph/submodules/运行时治理与持久化/overview]]）。
- **竞争下的最终一致**：`_recovery_attempts` 只在 `recovery_node` 内写，天然串行，不存在计数丢失；`wrap_recovery_node` 的 `max_attempts` 提供了兜底收敛点，保证自愈循环必然终止。
