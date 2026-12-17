---
title: 领域能力组件 状态迁移
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - components/planning/dispatcher.py:DagTaskDispatcher._run_dag_batch()
  - components/planning/dispatcher.py:DagTaskDispatcher._apply_phase_one_budget()
  - components/planning/dispatcher.py:DagTaskDispatcher._apply_phase_two_budget()
  - components/planning/step_runner.py:StepRelayGovernor
  - components/reflection/__init__.py
  - components/incident_triage/engine.py:TriageEngine.triage()
confidence: high
status: active
---

# 状态迁移：领域能力组件

> 本子模块有**两条明确的状态机**（DAG 步骤执行生命周期、预算相位切换）与**一条治理态晋升链**（反思预算卡的 debug → gold → release）。三者共同决定「一次宏观任务能不能收卷」。

## 状态定义

### 1.1 DAG 步骤执行状态（`status_map` / `StepExecutionRecord`）

| 状态 | 判定 | 证据 |
|---|---|---|
| `PENDING` | 步骤在 `plan.steps` 中但未在 `completed` / `status_map` 中 | `_run_dag_batch` 的 `pending` 计算 |
| `RUNNING` | 已取得 `_semaphore`（并发上限 `max_concurrency`）正在执行 | `_semaphore = asyncio.Semaphore(max(1, max_concurrency))` |
| `COMPLETED` | 记录进 `Dict[int, StepExecutionRecord]`，id 进入已完成列表 | 三元组返回值 |
| `FAILED` | 执行抛错 → 错误串（第二项）非空 | 返回值第二项 `Optional[str]` |
| `ABORTED` | `abort_event` 被置位，或 `_dispatch` 捕获 `asyncio.CancelledError` → **直接 return**，不记错误、不重试 | `_run_dag_batch` 内部 |
| `RELAYED`（接力态） | 单步达 `max_worker_rounds` 上限 → `StepRelayGovernor` 交卷，`relay_events += 1` | `StepRelayGovernor` |
| `RESTORED`（断点恢复态） | 从 `dag_checkpoint:step_N` 恢复，进入 `completed` 初始集 | `_restore_state()`（dispatcher 120–201 行，`confidence: medium`） |

- **合法组合约束**：`ABORTED` 与 `FAILED` 互斥（取消不算失败）；`RELAYED` 是「未完成但已交卷」，**不是** `COMPLETED`，重规划时须重跑（`confidence: medium`）。

### 1.2 预算相位状态

| 状态 | 判定 | 证据 |
|---|---|---|
| `PHASE_1`（裸 intent） | plan 尚不存在，只有 `RouteDecision.params['intent']` | `_apply_phase_one_budget(intent)` |
| `PHASE_2`（细键） | `ExecutionPlan` 已生成（含 `steps` / `declared_complexity`） | `_apply_phase_two_budget(intent, plan)` |

- 相位 2 会**即时重建** `_semaphore` / `_max_replans` / `_max_step_relays` / `StepRelayGovernor` 并推给 `step_runner.update_runtime()`；任意相位都**只收紧不放开**。

### 1.3 预算卡治理态（反思产物）

| 状态 | 含义 | 证据 |
|---|---|---|
| `debug`（候选区） | 反思**唯一**可写状态 | `reflection/__init__.py` 原则②（D5） |
| `gold` | 晋升后的权威候选 | 同上（晋升规则由治理层把关） |
| `release` | 正式生效 | 同上 |

- 门禁字段（在本仓 wiki 卡读写中已被消费）：`maturity`、`sample_size`、`confidence`、`policy_version`；`sample_size < 20` 或 `confidence < 0.7` 时不通过 level_0/level_1 门禁，解析回退下一层（见 [[repos/Langgraph/submodules/配置与预算治理/state-transition]]）。

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> PENDING: ExecutionPlan 生成（steps 入表）
    PENDING --> RUNNING: 取得 semaphore（<= max_concurrency）
    RUNNING --> COMPLETED: 步执行成功 → StepExecutionRecord
    RUNNING --> RELAYED: 达 max_worker_rounds → StepRelayGovernor 交卷（relay_events += 1）
    RUNNING --> FAILED: 抛错 → 错误串非空
    RUNNING --> ABORTED: abort_event 置位 / CancelledError（直接 return）
    RELAYED --> PENDING: 重规划（replans < max_replans）保留 prior_completed
    FAILED --> PENDING: 重规划（replans < max_replans）
    PENDING --> RESTORED: 从 dag_checkpoint:step_N 恢复
    RESTORED --> COMPLETED: 已完成的直接计入 completed
    COMPLETED --> [*]: 全部步骤完成 → 任务验证成功事件
    ABORTED --> [*]: 任务取消（不重规划）

    state "预算相位" as PH {
        [*] --> PHASE_1
        PHASE_1 --> PHASE_2: ExecutionPlan 生成（resolve_for_plan 即时重建上限）
        PHASE_2 --> PHASE_2: 重规划后再次收紧（不回退放宽）
    }

    state "预算卡治理态" as CARD {
        [*] --> debug
        debug --> gold: 三阶段治理晋升（门禁 sample_size>=20 且 confidence>=0.7）
        gold --> release
    }
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作 |
|---|---|---|---|
| `PENDING` | `RUNNING` | 依赖步骤已完成且取得并发信号量 | 组装步骤载荷（`StepPayloadManager`） |
| `RUNNING` | `COMPLETED` | 步执行成功 | 写 `StepExecutionRecord`；id 进已完成列表；写 DAG 检查点卡片 |
| `RUNNING` | `RELAYED` | 单步达 `max_worker_rounds` 且 `relays_used < max_step_relays` | `StepRelayGovernor.relay_handler` 交卷；`relay_events += 1`；步留待重规划 |
| `RUNNING` | `FAILED` | 抛异常且非 `CancelledError` | 错误串置位，退出本批 |
| `RUNNING` | `ABORTED` | `abort_event` 置位或 `CancelledError` | `_dispatch` 直接 return，**不重试不重规划** |
| `FAILED` / `RELAYED` | `PENDING` | `replans_used < max_replans` | 触发重规划（`telemetry.emit_replanning_started`），**保留 `prior_completed`** |
| `PENDING` | `RESTORED` | 进程重启后 `_restore_state()` 读到 `dag_checkpoint:step_N` | 已完成的直接并入 `completed` |
| `PHASE_1` | `PHASE_2` | `ExecutionPlan` 生成 | `resolve_for_plan()` → 重建上限 → `step_runner.update_runtime()` |
| `debug` | `gold` / `release` | 走三阶段治理规则且过门禁 | 反思组件本身**不执行**此迁移（只写 debug） |

## 迁移优先级与冲突

1. **`ABORTED` 优先于 `FAILED`**：`CancelledError` 直接 return，不进入失败分支，因此**取消不会消耗 `max_replans`**（`confidence: high`）。
2. **重规划优先于接力**：批次失败先走重规划重建剩余计划；`max_replans` 或 `max_step_relays` 任一耗尽即止损（`confidence: medium`）。
3. **相位 2 收紧优先于相位 1 设定**：相位 2 的「重建」覆盖相位 1 的 `apply_budget()` 结果；回退 legacy `max_rounds` 只在 18 项业务键缺省时发生（`confidence: high`）。
4. **`completed` 不可回退**：重规划通过 `prior_completed` 保住已完成步骤，不存在「重规划后把已完成步骤置回 PENDING」的合法路径（`confidence: high`）。
5. **治理态迁移只有单向**：`debug → gold → release`，且**只能由治理规则触发**；反思组件写 `gold`/`release` 属违规（`confidence: high`）。
6. **`TriageEnvelope` 无跨轮状态**：`TriageEngine.triage()` 三段 stage 在单次调用内完成，不持有跨调用状态（`confidence: medium`）。

相关页面：[[repos/Langgraph/submodules/领域能力组件/overview]] · [[repos/Langgraph/submodules/领域能力组件/data-models]] · [[repos/Langgraph/submodules/领域能力组件/constrains]] · [[repos/Langgraph/candidate-flow]]
