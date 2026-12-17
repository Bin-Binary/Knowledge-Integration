---
title: 配置与预算治理 · 数据结构
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
sources:
  - sources/Langgraph/config/complexity_policy.json
  - sources/Langgraph/config/task_type_catalog.json
  - sources/Langgraph/config/budget_policy.json
  - sources/Langgraph/config/system_config.py
  - sources/Langgraph/config/execution_budget.py
  - sources/Langgraph/config/persistence_budget.py
  - sources/Langgraph/config/budget_key_config.py
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/infra/budget/resolution.py
  - sources/Langgraph/infra/budget/sources/policy_seed.py
---

# 配置与预算治理 · 数据结构

## 一、配置文件结构（**已逐字取证**）

### 1.1 `config/complexity_policy.json`（复杂度打分表，version 1.0）

| 打分维度 | tiers（`upto` → `score`） | 语义 |
|---|---|---|
| `step_count` | 1→0、3→1、5→2、其余(null)→3 | 计划步骤数 |
| `dependency_depth` | 1→0、2→1、其余→2 | DAG 依赖深度（由 `PlanStep.depends_on` 派生） |
| `worker_count` | 1→0、3→1、其余→2 | 参与的 worker 数 |
| `write_step` | 固定 `score: 1` | 含写盘/副作用类步骤的固定加权 |
| `level_thresholds` | `high: 4`、`medium: 2` | 总分 ≥4 → high；≥2 → medium；否则 low |

### 1.2 `config/task_type_catalog.json`（任务类型目录，version 1.0）

| 字段 | 值/语义 |
|---|---|
| `unknown_key` | `"__unknown__"`：未识别任务类型的兜底键 |
| `types.chitchat` | 纯社交寒暄、礼貌问候与身份询问 → `refine_by_worker_sig: false` |
| `types.general_qa` | 技术问答、概念解释、内部文档查询或单步文本处理 → `false` |
| `types.complex_plan` | 需拆解为多个关联子步骤、跨维度对比或含先后依赖的复杂任务 → `true`（**唯一进入细键 level_0 的类型**） |

### 1.3 `config/budget_policy.json`（level_2 冷启动种子）

由 `PolicySeedSource._load()` 解析：读取 `policy_version` 与 `entries[]`，每条 `entry` 按 `(task_type, complexity)` 建索引（`complexity` 统一小写归一）。数值字段自动发现——**除元数据外的所有数值字段都进资源袋**。

## 二、配置对象（`config/**`）

| 对象 | 角色 | 关键成员（已取证/待复核） |
|---|---|---|
| `AgentSystemConfig` | 系统配置组合根 | `load_from_json()`、`get_llm_profile()`；聚合下挂各子配置 |
| `ServerConfig` / `LLMProfileConfig` / `IntentComponentConfig` / `InternalKnowledgeConfig` / `PlanningConfig` / `AgentWorkspaceConfig` / `ExceptionHandlingConfig` / `IntegrationConfig` | 系统配置子模型（`system_config.py`） | 成员以源码为准 |
| `ExecutionBudgetConfig` | 执行预算总配置 | 子块：`BudgetDefaults`、`WorkerBudgetDefaults`、`PolicyGateConfig`、`ThreadReuseConfig`、`MemoryGovernanceConfig`、`GcConfig`、`CheckpointConfig`、`L3MemoryConfig`；方法：`rounds_for()`、`default_allocations()`、`planner_params()`、`dispatcher_params()`、`spec_overrides()` |
| `PersistenceBudgetConfig` | 持久化侧预算（线程复用/GC 阈值） | 成员以源码为准 |
| `BudgetKeyPolicyConfig` | 预算键一侧策略（任务类型白名单、复杂度阈值、权重覆写） | 成员以源码为准 |

## 三、预算解析对象（`infra/budget/**`）

| 对象 | 角色 | 关键字段 |
|---|---|---|
| `BudgetKey` | 预算查找键（`keys.py`） | `task_type`、`complexity`、`intent`；方法 `worker_signature()`（由计划形状派生签名串，如 `write|2-3`） |
| `BudgetCard` | 一张预算卡 | `card_id`、`allocations`（数值袋）、`confidence`、`sample_size`、`policy_version` |
| `BudgetCardSource` | 来源协议（`@runtime_checkable`） | `level`、`requires_gate`、`lookup(key) -> Optional[BudgetCard]` |
| `BudgetCardSourceRegistry` | 来源注册表 | `register(name, level=..., requires_gate=...)` 装饰器注册；按 level 组装可用来源 |
| `LEVEL_POLICY` | 层级编号常量（`resolution.py`） | level_0 细键卡 / level_1 粗键卡 / level_2 种子 / level_3 静态表 |
| `PolicySeedSource` | level_2 来源（`sources/policy_seed.py`） | `level=LEVEL_POLICY(2)`、`requires_gate=False`、`_SEED_SAMPLE_SIZE=10**6`；`card_id = "policy_seed__{task_type}__{complexity}"` |
| `WikiCardSource` | level_0/level_1 来源（`sources/wiki_card.py`） | 扫描工作区 `20_wiki` 的结构化预算卡；按门禁 `confidence ≥ 0.7` + `sample_size ≥ 20` 决定可用性 |
| `BudgetResolution` | 解析结果 | 数值袋（`allocations`）+ 命中来源/层级元信息，供 planner / dispatcher / worker spec 消费 |

## 四、`PolicySeedSource.lookup()` 的三级退化顺序（**逐字取证**）

| 顺序 | 查找键 | 命中条件 |
|---|---|---|
| 1 | `(task_type, complexity)` | 细键种子条目 |
| 2 | `(intent, complexity)` | 细键 miss 时按裸 intent 退化 |
| 3 | `(intent, "high"/"medium"/"low")` | 仅当 `task_type == intent` 时，按 `high → medium → low` 依次兜底 |
| — | `None` | 全部 miss → 交由下一层（level_3 静态表） |
| 附加 | `not allocations` | 清洗后无数值 → 视为 miss（`logger.debug` 后跳过） |

## 五、相关页面

[[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/submodules/配置与预算治理/state-transition]] · [[repos/Langgraph/submodules/配置与预算治理/api-both]] · [[repos/Langgraph/data-models]] · [[repos/Langgraph/submodules/契约与协议层/data-models]]
