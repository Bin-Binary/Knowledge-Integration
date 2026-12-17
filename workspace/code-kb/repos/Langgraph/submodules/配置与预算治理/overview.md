---
title: 配置与预算治理 · 子模块概览
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
public-entry:
  - config/system_config.py:AgentSystemConfig.load_from_json()
  - config/business_config.py:load_business_config()
  - config/execution_budget.py:ExecutionBudgetConfig.rounds_for()
  - infra/budget/builder.py:build_budget_resolver()
  - infra/budget/resolution.py:BudgetResolver.resolve_for_intent()
depends-on:
  - Langgraph/submodules/契约与协议层
sources:
  - sources/Langgraph/config/system_config.py
  - sources/Langgraph/config/business_config.py
  - sources/Langgraph/config/execution_budget.py
  - sources/Langgraph/config/persistence_budget.py
  - sources/Langgraph/config/budget_key_config.py
  - sources/Langgraph/config/budget_policy.json
  - sources/Langgraph/config/complexity_policy.json
  - sources/Langgraph/config/task_type_catalog.json
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/infra/budget/resolution.py
  - sources/Langgraph/infra/budget/builder.py
  - sources/Langgraph/infra/budget/sources/policy_seed.py
  - sources/Langgraph/infra/budget/sources/wiki_card.py
---

# 配置与预算治理 · 子模块概览

## 模块定义

把"运行期可调的行为边界"从代码里搬出去并统一治理：**`config/**` 负责配置的加载、归一化、默认值补齐与环境变量覆盖；`infra/budget/**` 负责把「任务类型 + 复杂度」翻译成一组可分配的预算数值（`max_rounds`、`max_step_relays`、`max_replans`、`max_concurrency` 等），并按四层来源逐级回退解析**。这一层决定了 agent "能用多少轮、能并行几步、什么情况收卷"，是运行时行为的**唯一收敛点**。

## 职责与组成

| 分区 | 文件 | 职责 |
|---|---|---|
| 系统配置 | `config/system_config.py` | `AgentSystemConfig` 组合根：从 json 加载全部子配置，按白名单注入 `SERVER_*` / `KNOWLEDGE_*` 环境变量，并把 `OPENAI_API_KEY` 注入所有未显式设置 `api_key` 的 LLM profile；`get_llm_profile()` 取模型档 |
| 业务目录 | `config/business_config.py` | `load_business_config()` 加载并**跨文件一致性校验** `intent_catalog.json` + `route_catalog.json`（模型来自 `schemas.intent_and_route_catalog`） |
| 执行预算 | `config/execution_budget.py` | `ExecutionBudgetConfig`：预算默认值、worker 默认值、策略门禁参数、线程复用、记忆治理、GC、检查点、L3 记忆等子配置；`rounds_for()` / `default_allocations()` / `planner_params()` / `dispatcher_params()` / `spec_overrides()` |
| 持久化预算 | `config/persistence_budget.py` | 线程复用 TTL、轮次后写入、GC 阈值等持久化侧数值 |
| 预算键策略 | `config/budget_key_config.py` | 预算键一侧的策略配置：任务类型白名单、复杂度阈值、权重覆写等 |
| 预算键算法 | `infra/budget/keys.py` | `BudgetKey`（task_type / complexity / intent + `worker_signature()`），`__unknown__` 未知键兜底，复杂度打分 |
| 预算解析 | `infra/budget/resolution.py` | `BudgetCard`、`BudgetCardSource`、`BudgetCardSourceRegistry`、`BudgetResolver`、`sanitize_allocations`、`LEVEL_POLICY`（四层编号） |
| 预算装配 | `infra/budget/builder.py` | `build_budget_resolver()`：把策略文件 + 工作区 wiki 卡组装成可用的 resolver；消费 `plan.steps` / `plan.declared_complexity` 出执行面预算 |
| 来源 level_2 | `infra/budget/sources/policy_seed.py` | `PolicySeedSource`：`config/budget_policy.json` 的离线种子（冷启动兜底，`requires_gate=False`） |
| 来源 level_0/1 | `infra/budget/sources/wiki_card.py` | 扫描工作区 `20_wiki` 的结构化预算卡，按细键（level_0）/粗键（level_1）命中并过门禁 |

```mermaid
graph TD
    JSON["config/*.json（系统/预算/策略/目录 共 7 份）"] --> SYS["system_config.AgentSystemConfig"]
    ENV["环境变量 SERVER_* / KNOWLEDGE_* / OPENAI_API_KEY"] --> SYS
    JSON --> BIZ["business_config.load_business_config()"]
    SYS --> EXB["execution_budget.ExecutionBudgetConfig"]
    SYS --> PSB["persistence_budget / budget_key_config"]
    BIZ --> KEYS["infra/budget/keys.BudgetKey"]
    EXB --> KEYS
    KEYS --> RES["infra/budget/resolution.BudgetResolver"]
    WIKI["sources/wiki_card（20_wiki 预算卡，level_0/level_1）"] --> RES
    SEED["sources/policy_seed（budget_policy.json，level_2）"] --> RES
    EXB --> RES
    RES --> OUT["BudgetResolution（allocations 数值袋）"]
    OUT --> CONSUMER["消费方：planner / dispatcher / worker spec（领域能力组件）"]
```

## 对外提供的契约

- 四层预算解析：level_0（细键卡 `complex_plan/write|2-3`）→ level_1（粗键卡 `complex_plan`）→ level_2（`policy_seed`）→ level_3（静态表）。逐层细节见 [[repos/Langgraph/submodules/配置与预算治理/state-transition]]。
- 接口面：[[repos/Langgraph/submodules/配置与预算治理/api-both]]
- 数据结构：[[repos/Langgraph/submodules/配置与预算治理/data-models]]
- 约束与风险：[[repos/Langgraph/submodules/配置与预算治理/constrains]]
- 与执行器的耦合点：[[repos/Langgraph/submodules/配置与预算治理/feature-coupling]]

## 依赖关系

**依赖（出）：**

| 依赖对象 | 依赖内容 | 证据 |
|---|---|---|
| [[repos/Langgraph/submodules/契约与协议层/overview]] | `config/business_config.py` import `schemas.intent_and_route_catalog` 的 `AgentBusinessConfig` / `IntentCatalog` / `RouteCatalog` 做目录校验（`confidence: high`） | `config/business_config.py` |
| 标准库 / 第三方 | `json`、`pathlib`、`dataclasses`、pydantic v2 | `config/**` 各文件 |

> `infra/budget/keys.py` 与 `resolution.py` 内自带 `TaskTypeCatalogProtocol` / `ComplexityPolicyProtocol` / `BudgetCardSource` 鸭子契约，**未**走 `protocols` 包（见 [[repos/Langgraph/submodules/契约与协议层/constrains]] R2）。

**被依赖（入）：**

| 依赖方 | 用途 |
|---|---|
| [[repos/Langgraph/submodules/装配与接入网关/overview]] | 组合根加载 `AgentSystemConfig` 并把各子配置注入 DI 阶段 |
| [[repos/Langgraph/submodules/领域能力组件/overview]] | planner / dispatcher / worker 消费预算解析结果（相位 1 粗键、相位 2 细键） |
| [[repos/Langgraph/submodules/图编排内核/overview]] | 节点侧读取预算/策略门禁相关的运行期开关（推断，`confidence: medium`） |

## 相关流程

- [[repos/Langgraph/candidate-flow]] 第 10 条「预算两层解析与运行期收紧」：`components/planning/dispatcher.py:_apply_phase_one_budget()` → `infra/budget/builder.py:resolve_for_intent()`
- 同清单第 12 条「运行期数据治理与遥测」：`infra/maintenance/session_gc.py` 与 `scheduler.py` 读取本层的 GC / 持久化预算

## 相关页面

[[repos/Langgraph/overview]] · [[repos/Langgraph/architecture]] · [[repos/Langgraph/specifications]]（配置项与开关汇总） · [[repos/Langgraph/resource-analysis]] · [[repos/Langgraph/constraints]]
