---
title: 配置与预算治理 · 接口面（提供与依赖）
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: medium
status: active
public-entry:
  - config/system_config.py:AgentSystemConfig.load_from_json()
  - infra/budget/builder.py:build_budget_resolver()
sources:
  - sources/Langgraph/config/system_config.py
  - sources/Langgraph/config/execution_budget.py
  - sources/Langgraph/infra/budget/keys.py
  - sources/Langgraph/infra/budget/resolution.py
  - sources/Langgraph/infra/budget/builder.py
  - sources/Langgraph/infra/budget/sources/policy_seed.py
  - sources/Langgraph/infra/budget/sources/wiki_card.py
---

# 配置与预算治理 · 接口面（提供与依赖）

## 一、本主题对外提供的接口

### 1.1 配置侧（`config/**`）

| 入口 | 签名/形态 | 语义 |
|---|---|---|
| `AgentSystemConfig.load_from_json(...)` | 类方法 → `AgentSystemConfig` | 组合根：读取系统配置 json，补齐默认值，叠加环境变量白名单覆盖 |
| `AgentSystemConfig.get_llm_profile(name)` | → LLM profile 配置 | 按键取模型档（端点、模型、`api_key`、温度等） |
| `load_business_config(...)` | `config/business_config.py` 顶层函数 → `AgentBusinessConfig` | 加载意图目录 + 路由目录并做跨文件一致性校验，不一致即抛错（fail-fast） |
| `ExecutionBudgetConfig.rounds_for(...)` | → int | 按规格/默认值给出轮次上限 |
| `ExecutionBudgetConfig.default_allocations()` | → 数值袋（dict） | **预算键白名单的唯一来源**（见下方约束） |
| `ExecutionBudgetConfig.planner_params()` / `dispatcher_params()` | → dict | 分别给 planner / dispatcher 的构造参数 |
| `ExecutionBudgetConfig.spec_overrides(...)` | → dict | 生成执行器 spec 的预算覆写项（注入 worker 的键名必须与字段同名） |

### 1.2 预算侧（`infra/budget/**`）

| 入口 | 语义 |
|---|---|
| `build_budget_resolver(...)` | 组装 `BudgetResolver`：登记 `wiki_card`（level_0/level_1）与 `policy_seed`（level_2），合并静态表（level_3） |
| `BudgetResolver.resolve_for_intent(intent, ...)` | 相位 1：按裸 intent 取名，**物理跳过 level_0**（细键需要 task_type，此相位还没有） |
| `BudgetResolver.resolve_for_plan(plan, intents, ...)` | 相位 2：消费 `plan.steps` / `plan.declared_complexity` 计算 `worker_signature()` 取细键卡；缺失则回退粗键/种子层 |
| `BudgetKey`（`keys.py`） | 预算键值对象；`worker_signature()` 由步骤数与依赖深度等派生 |
| `BudgetCardSourceRegistry.register(source, level=..., requires_gate=...)` | 来源注册装饰器（`policy_seed`、`wiki_card` 均以此注册） |
| `BudgetCardSourceRegistry` 的发现/组装方法 | 按 level 枚举可用来源，逐层尝试 |
| `sanitize_allocations(payload, allowed_keys, origin=...)` | 把任意载荷清成数值袋：剔除元数据/布尔/非数值，白名单外键告警丢弃 |
| `PolicySeedSource.lookup(key)` | level_2 查表：`(task_type, complexity)` → `(intent, complexity)` → `(intent, high/medium/low)` 三级退化 |
| `parse_budget_card` / 卡面数字解析器（`roots/wiki_card` 侧） | 从 Obsidian 预算卡 frontmatter + 表格抽取数值袋 |

> 上表中个别方法的确切形参名以源码为准（`confidence: medium`）；**方法名与语义**来自 Step #4/#10 的取证读，未在本次写入时二次重读。

## 二、本主题依赖的外部接口

| 外部依赖 | 用途 | 证据 |
|---|---|---|
| `config/*.json`（7 份：系统配置、`budget_policy.json`、`complexity_policy.json`、`task_type_catalog.json`、`intent_catalog.json`、`route_catalog.json`、预算/持久化侧策略） | 全部可调数值与目录的唯一物理来源 | `config/` 目录清单 |
| 环境变量 `SERVER_*`、`KNOWLEDGE_*` | 白名单字段的运行期覆盖（仅覆写列入白名单的字段） | `config/system_config.py` |
| 环境变量 `OPENAI_API_KEY` | 注入所有**未显式配置** `api_key` 的 LLM profile | `config/system_config.py` |
| `schemas.intent_and_route_catalog` | 业务目录校验模型 | `config/business_config.py` import |
| 工作区知识库 `20_wiki` 目录（结构化预算卡） | level_0/level_1 的权威来源（需过门禁） | `infra/budget/sources/wiki_card.py` |
| `pydantic` v2 / `pydantic-settings` | 配置模型校验与设置加载 | `config/**` |
| `logging` | 冲突告警（卡 vs 种子漂移）、白名单外键丢弃告警 | `infra/budget/resolution.py`、`policy_seed.py` |

## 三、返回

[[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/submodules/配置与预算治理/data-models]] · [[repos/Langgraph/api-surface]] · [[repos/Langgraph/api-depend]]
