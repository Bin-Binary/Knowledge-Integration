---
title: 配置与预算治理 · 状态与生命周期
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
sources:
  - sources/Langgraph/infra/budget/resolution.py
  - sources/Langgraph/infra/budget/sources/policy_seed.py
  - sources/Langgraph/infra/budget/sources/wiki_card.py
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/config/task_type_catalog.json
  - sources/Langgraph/config/complexity_policy.json
---

# 配置与预算治理 · 状态与生命周期

本主题的状态机不是"对象字段状态"，而是**预算解析的回退状态机**（一次解析内的层级遍历），以及**预算键的相位迁移**（相位 1 → 相位 2）。

## 一、预算解析四级回退状态机

```mermaid
stateDiagram-v2
    [*] --> KeyBuilt: 构造 BudgetKey（task_type/complexity/intent）
    KeyBuilt --> PhaseCheck: 相位判定
    PhaseCheck --> L0: 相位 2（细键可用）
    PhaseCheck --> L1: 相位 1（物理跳过 level_0，intent 覆盖 task_type）
    L0 --> Gated: 命中细键卡
    L0 --> L1: miss
    Gated --> Hit: confidence≥0.7 且 sample_size≥20
    Gated --> L1: 未过门禁
    L1 --> L2: 粗键卡 miss 或未过门禁
    L1 --> Hit: 粗键卡过门禁
    L2 --> L3: 种子三级退化全 miss
    L2 --> Hit: policy_seed 命中（requires_gate=False）
    L3 --> Hit: 静态表兜底
    Hit --> [*]: 输出 BudgetResolution（数值袋）
```

| 迁移 | 触发条件 | 动作/判定 |
|---|---|---|
| `KeyBuilt → PhaseCheck` | `resolve_for_intent()`（相位 1）/ `resolve_for_plan()`（相位 2） | 相位 2 由 `plan.steps` + `declared_complexity` 算 `worker_signature()`；相位 1 无计划可用 |
| `→ L0` | 相位 2 且任务类型 `refine_by_worker_sig=true`（仅 `complex_plan`） | 查细键卡（如 `complex_plan/write|2-3`） |
| `L0 → Gated` | 命中卡 | 双门禁校验：`confidence ≥ 0.7` **且** `sample_size ≥ 20` |
| `L0/L1 → L1/L2` | miss 或门禁未过 | 逐层下探，**不跳级**；每层尝试均记日志 |
| `L2 → Hit` | 种子命中 | 三级退化：`(task_type, complexity)` → `(intent, complexity)` → `(intent, high/medium/low)` |
| `L2 → L3` | 种子无可用数值 | 回到代码内静态表兜底 |
| `Hit → 输出` | 任一来源命中即止 | 冲突时**卡片优先**并 warning 记录漂移；输出 `BudgetResolution`（数值袋） |

**当前工作区的实际落点**：三张结构化预算卡 `confidence=0.72`（过）、`sample_size=4`（不过，门限 20）→ 门禁未通过 → 解析**跳过 level_0 与 level_1，落在 level_2 种子**（`max_rounds=16`、`max_step_relays=3`）。证据见 [[repos/Langgraph/submodules/配置与预算治理/constrains]] R4。

## 二、预算键的相位迁移（粗键 → 细键）

| 相位 | 时点 | 键 | 典型取值 | 说明 |
|---|---|---|---|---|
| 相位 1 | `plan` 生成**前**（dispatcher 入口） | 粗键 `complex_plan` | `max_rounds=16` | `_apply_phase_one_budget()` 先收紧 planner 自身探测轮次，防止规划阶段无限探索 |
| 相位 2 | `plan` 生成**后**（派发 worker 前） | 细键 `complex_plan/write|2-3` | `max_rounds=16` / `max_step_relays=3` | 按执行器签名细化，**只收紧不放开** |

```mermaid
stateDiagram-v2
    [*] --> Phase1: 收到复杂意图（无 plan）
    Phase1 --> Plan: 按粗键预算执行 planner
    Plan --> Phase2: plan.steps 就绪，算 worker_signature()
    Phase2 --> Execute: 按细键预算执行 worker/DAG
    Execute --> [*]
```

| 迁移 | 触发 | 不变式 |
|---|---|---|
| 相位 1 → 相位 2 | `ExecutionPlan` 生成完毕 | 细键预算**不得大于**相位 1 授予的预算（只收紧不放开） |
| 相位 2 → 执行 | dispatcher 派发 | 同一 plan 内各 worker 的预算按 spec 覆写注入；注入键须与 spec 字段同名 |

## 三、复杂度判定状态（`declared` vs `derived`）

| 状态 | 含义 | 处理 |
|---|---|---|
| 一致 | 计划自报 `declared_complexity` == 策略打分（`complexity_policy.json` 四维打分，≥4→high、≥2→medium） | 直接使用 |
| 漂移（自报 < 打分） | 计划低估自身复杂度 | **取更高档**（永不欠预算），并记录漂移告警 |
| 缺失 | 计划未自报 | 用策略打分结果 |

## 四、相关页面

[[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/submodules/配置与预算治理/constrains]] · [[repos/Langgraph/submodules/配置与预算治理/data-models]] · [[repos/Langgraph/submodules/契约与协议层/state-transition]]
