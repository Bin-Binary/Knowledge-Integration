---
title: 配置与预算治理 · 设计约束与风险
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
sources:
  - sources/Langgraph/infra/budget/resolution.py
  - sources/Langgraph/infra/budget/sources/policy_seed.py
  - sources/Langgraph/infra/budget/sources/wiki_card.py
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/config/complexity_policy.json
  - sources/Langgraph/config/task_type_catalog.json
  - sources/Langgraph/config/execution_budget.py
  - sources/Langgraph/config/system_config.py
---

# 配置与预算治理 · 设计约束与风险

## 一、硬约束（写入即校验）

| 约束 | 内容 | 违反后果 |
|---|---|---|
| 预算默认值完整性 | `ExecutionBudgetConfig` 的默认值袋**必须**包含 `max_step_relays`、`max_replans`、`max_concurrency`，否则构造期抛 `ValueError` | 启动即失败（有意 fail-fast，避免接力/重规划机制缺参静默退化） |
| 数值袋洁净 | 由 `sanitize_allocations(payload, allowed_keys, origin=...)` 统一清洗：元数据（`card_id`/`confidence`/`sample_size`/`policy_version` 等）、布尔值、非数值一律剔除；白名单外键告警后丢弃 | 脏值进入 `max_rounds` 会导致预算失真或类型错误 |
| 层级不可跳级 | 解析严格按 level_0 → level_1 → level_2 → level_3 顺序回退，命中即止 | 跳级会绕过门禁 |
| 相位 1 不查细键 | 相位 1（`plan` 尚未生成）物理跳过 level_0，并按 **intent** 覆盖 `task_type` 作为粗键来源 | 相位 1 无 `task_type` 可用，若强查细键只会恒 miss 并拖长解析 |
| 门禁双条件 | 卡片需 `confidence ≥ 0.7` **且** `sample_size ≥ 20` 才可通过门禁；`policy_seed` 声明 `requires_gate=False`（种子无需门禁） | 少数样本的高置信卡会污染预算 |
| 冲突策略 | 卡片与 `policy_seed` 同为命中来源且数值冲突时，**以卡片为准**并 `logger.warning` 记录漂移 | 静默覆盖会让预算事故不可追溯 |
| 复杂度取高 | `declared_complexity`（计划自报）与 `derived`（策略打分）不一致时取**更高**档（永不欠预算） | 取低会让复杂计划被预算饿死 |

## 二、风险登记

### R1（中）`policy_seed` 伪造 `sample_size = 10^6`

`PolicySeedSource` 为种子卡硬编码 `sample_size=10**6`、`confidence=1.0`（`_SEED_SAMPLE_SIZE`），目的是让"冷启动兜底"在数值上不会被门禁逻辑拦下。当前因为 `requires_gate=False` 尚无问题，但**一旦有人给 level_2 打开门禁，种子会伪装成"百万样本的权威卡"**。建议：把"是否需要门禁"与"sample_size 数值"解耦，或给种子卡标注 `origin=policy_seed` 的显式降级标记。

### R2（中）白名单是"默认值袋"的函数，改名即失效

`allowed_keys` 由 `default_allocations()` 推导，工作区预算卡中的 `max_rounds` 需靠兼容别名才进入白名单（worker 侧默认键为 `max_worker_rounds` 形态）。任何一次键名调整都可能让既有预算卡**静默变成"未知键被丢弃"**——只留一行 warning。建议：在单测里固化"卡面常用键 ⊆ 白名单"断言。

### R3（中）环境变量覆盖只认白名单

`SERVER_*` / `KNOWLEDGE_*` 只覆盖列入白名单的字段，其余环境变量被忽略；`OPENAI_API_KEY` 会注入**所有未显式设置 `api_key`** 的 LLM profile——多 profile 场景下等于共用一把 key，若需要不同 key 必须逐 profile 显式配置。这是部署期最容易"以为覆盖了其实没覆盖"的点。

### R4（实测，跨来源交叉验证）本工作区三张预算卡均未过门禁 → 实际生效的是 level_2 种子

以本 workspace 的三张结构化预算卡为例（`budget_policy__complex_plan_write-2-3__high`、`budget_policy__complex_plan__high`，及粗/细键同源同步的第三张）：

| 项 | 值 | 门禁判定 |
|---|---|---|
| `confidence` | 0.72 | ≥ 0.7 ✅ |
| `sample_size` | 4 | < 20 ❌ |
| `maturity` | `debug` | 未达门禁阈值 |

结论：**双条件未同时满足 → level_0/level_1 均回退 → 生效值来自 `config/budget_policy.json` 的 level_2 种子（`max_rounds=16` / `max_step_relays=3`）**。这与卡片自身备注（"sample_size=4 低于门禁阈值 20，解析器会继续回退到 level_2 种子，`config/budget_policy.json` 已同步为 16/3"）完全一致，可作为门禁逻辑正确性的**实证样例**（`confidence: high`）。

### R5（低）粗键与细键数值需人工保持同步

`complex_plan`（粗键，相位 1）与 `complex_plan/write|2-3`（细键，相位 2）是两张独立卡，仓内**没有**自动同步机制。二者数值不一致会导致"plan 阶段与执行阶段预算跳变"。当前两者同为 16/3，属人工约定。

## 三、相关页面

[[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/submodules/配置与预算治理/state-transition]] · [[repos/Langgraph/submodules/配置与预算治理/api-both]] · [[repos/Langgraph/constraints]] · [[repos/Langgraph/resource-analysis]]
