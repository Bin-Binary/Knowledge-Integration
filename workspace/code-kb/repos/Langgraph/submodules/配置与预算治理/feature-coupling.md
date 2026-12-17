---
title: 配置与预算治理 · 特性耦合
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
sources:
  - sources/Langgraph/config/execution_budget.py
  - sources/Langgraph/config/budget_key_config.py
  - sources/Langgraph/config/complexity_policy.json
  - sources/Langgraph/config/task_type_catalog.json
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/infra/budget/builder.py
  - sources/Langgraph/infra/budget/resolution.py
---

# 配置与预算治理 · 特性耦合

## 一、预算数值 → 执行器的注入链（改一个键名会静默失效）

```mermaid
graph LR
    JSON["config/*.json 默认值与策略"] --> ALLOC["default_allocations() 数值袋（白名单来源）"]
    WIKI["20_wiki 预算卡（case 级经验值）"] --> RES["BudgetResolver 四级回退"]
    SEED["budget_policy.json 种子"] --> RES
    ALLOC --> RES
    RES --> BIND["键名 → 目标签名绑定（infra/param_binding）"]
    BIND --> PW["planner 构造参数（相位 1：粗键）"]
    BIND --> DW["dispatcher / worker spec（相位 2：细键）"]
```

- **耦合点 A（键名同名字段）**：`spec_overrides()` 产出的键必须与目标 spec 字段同名，否则注入被静默忽略——预算"看起来配了其实没生效"。
- **耦合点 B（白名单来源单一）**：`sanitize_allocations(allowed_keys=...)` 的 `allowed_keys` 来自 `ExecutionBudgetConfig.default_allocations()`。**新增 / 改名一个预算键，必须同时改默认值定义与策略文件**，否则新键被当作"未知键"告警丢弃。
- **耦合点 C（别名形态）**：工作区三张预算卡使用的 `max_rounds` 并非 `default_allocations()` 的默认键形态（worker 侧默认键以 `max_worker_rounds` 形态出现），需靠兼容别名映射才进入白名单。这是最容易在改名时静默失效的一环（细节以 `infra/budget/keys.py` / `resolution.py` 为准，深挖流程 10 时复核）。

## 二、复杂度策略 ↔ 预算卡键的耦合

- `config/complexity_policy.json` 是**打分表**：`step_count`（≤1→0、≤3→1、≤5→2、其余 3）、`dependency_depth`（≤1→0、≤2→1、其余 2）、`worker_count`（≤1→0、≤3→1、其余 2）、`write_step`（固定 1），总分 ≥4 判 `high`、≥2 判 `medium`、否则 `low`（`level_thresholds`）。
- 打分结果直接决定细键卡的 `complexity` 段 → **改阈值即改变"哪些计划会命中 high 档预算卡"**，影响面覆盖所有 DAG 任务。
- `config/task_type_catalog.json` 定义 3 类任务：`chitchat`（纯寒暄）、`general_qa`（技术问答/单步处理）、`complex_plan`（需拆解的多步复杂任务），并用 `refine_by_worker_sig` **决定是否进入细键（level_0）**——只有 `complex_plan` 为 `true`。未知任务类型统一落到 `unknown_key: "__unknown__"` 兜底。
  - 耦合含义：`refine_by_worker_sig=false` 的类型**永远拿不到细键卡**，其预算只能来自粗键或种子。

## 三、业务目录 ↔ 装配侧校验（与契约层双向）

- `intent_catalog.json` / `route_catalog.json` 的校验模型在 [[repos/Langgraph/submodules/契约与协议层/overview]]，加载器在本主题；校验失败直接阻断启动期（fail-fast）。因此"新增一个执行器目标"必须同步改 `route_catalog.json` 的 `target_node`，否则该 target 永远不可达。
- 反向证据价值：`route_catalog.json` 的 `target_node` 枚举是判定"组件是否图可达"的权威依据（`components/incident_triage` 即因此判定为非图可达，见 [[repos/Langgraph/candidate-flow]]）。

## 四、预算卡 ↔ 反思/固化回路（运行时治理侧）

- level_0/level_1 的卡面数值带 `confidence`、`sample_size`、`maturity` 元数据，只有过门禁（`confidence ≥ 0.7` 且 `sample_size ≥ 20`）才被采信；未过门禁的一律继续回退到 level_2 种子。
- 卡片由 `components/reflection` 侧的事件回路产出（`budget_miner` 类逻辑），因此形成闭环：**运行观测 → 反思挖卡 → 预算收敛 → 运行行为改变**。真值来源需在深挖流程 10 与 flow 12 时交叉验证。

## 五、相关页面

[[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/submodules/配置与预算治理/constrains]] · [[repos/Langgraph/submodules/配置与预算治理/state-transition]] · [[repos/Langgraph/submodules/契约与协议层/feature-coupling]]
