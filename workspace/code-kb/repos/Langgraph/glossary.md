---
title: Langgraph 术语表
type: glossary
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/docs/spec/SPEC-全链路资源预算收口提案.md
  - repos/Langgraph/config/budget_policy.json
  - repos/Langgraph/config/persistence_budget.py:CheckpointConfig
  - repos/Langgraph/config/persistence_budget.py:L3MemoryConfig
  - repos/Langgraph/config/persistence_budget.py:GcConfig
  - repos/Langgraph/graphs/state.py:MasterAgentState
  - repos/Langgraph/components/planning/relay_handler.py
  - repos/Langgraph/components/planning/dispatcher.py
  - repos/Langgraph/infra/budget/policy_compiler.py:main()
  - repos/Langgraph/infra/budget/sources/wiki_card.py
  - repos/Langgraph/infra/budget/resolution.py
confidence: medium
status: active
---

# 术语表 (Glossary)

> 本文件记录代码仓中的核心业务领域术语。
> 用于确保各场景术语使用的一致性和准确性。

<!-- 收录口径：仅收本仓自有的业务/运行时治理术语（预算、接力、记忆分层、收卷等）。
     命名规范类（frontmatter 键、okl-* 技能名、wikilinks）与通用技术词（SQLite / FastAPI / pydantic / LLM）
     不收录为本仓业务术语。
     中文全称多数为按英文全称与源码语义翻译所得，非源码字面量，故整页 confidence: medium；
     其中「使用场景」列为业务语义归纳（低置信度）。 -->

## 业务术语 (Business Terms)

| 缩略 | 英语全称 | 中文全称 | 使用场景 | 出处 |
|------|----------|----------|----------|------|
| DAG | Directed Acyclic Graph | 有向无环图 | 执行计划 `ExecutionPlan` 的步骤拓扑与并发调度，决定同轮可并发的 step 集合 | `repos/Langgraph/components/planning/dispatcher.py` |
| Relay / 棒 | Step Relay | 滚动接力 | 单步轮次耗尽后携带基线快照续棒执行，上限由 `max_step_relays` 控制（单步实际最多跑 `max_step_relays + 1` 棒） | `repos/Langgraph/components/planning/relay_handler.py` |
| Culmination | Process Culmination | 过程收卷 | worker 达成目标或触发止损时把过程坍缩为事件印记，对外工具名 `culminate_process` | `repos/Langgraph/docs/spec/SPEC-全链路资源预算收口提案.md` |
| Imprint / Baseline | Imprint Legacy / Baseline Snapshot | 过程印记 / 基线快照 | 接力与并发汇聚时继承的结构化静态基线，配 `reinject_baseline` 在每轮 LLM 调用前回注 | `repos/Langgraph/docs/spec/SPEC-全链路资源预算收口提案.md` |
| Budget Card | Budget Card | 预算卡 | 沉淀在 wiki 中的预算经验卡，frontmatter 键为 `max_rounds`/`max_step_relays`/`max_replans`/`max_concurrency` | `repos/Langgraph/infra/budget/sources/wiki_card.py` |
| Two-Phase Budget Evolution | Two-Phase Budget Evolution | 双相位预算演化 | 相位 1（plan 未生成，粗键）收紧 planner 探测轮次；相位 2（plan 已生成，细键）按执行器签名覆盖 worker 轮次，规则为「只收紧不放开」 | `repos/Langgraph/infra/budget/resolution.py` |
| Policy Gate | Policy Gate | 门禁 | 预算卡升格为权威源的准入判定：`sample_size ≥ 20` 且 `confidence ≥ 0.7`，未过则回退 level_2 种子 | `repos/Langgraph/infra/budget/policy_compiler.py:main()` |
| Task Type | task_type | 任务类型 | 预算定键链路 `intent → task_type → complexity → level_N 键` 的第一段，取值 `chitchat`/`general_qa`/`complex_plan` | `repos/Langgraph/config/task_type_catalog.json` |
| Complexity | complexity（low / medium / high） | 复杂度档位 | 与 task_type 共同决定命中的预算卡键与轮次分配 | `repos/Langgraph/config/complexity_policy.json` |
| Circuit Breaking + Guard Clause | Circuit Breaking / Guard Clause | 熔断降级 / 卫语句 | 卫语句判据 `relay_count > max_step_relays` 成立即抛 `RuntimeError`，超轮次即是熔断 | `repos/Langgraph/components/planning/relay_handler.py` |
| Risk Profile | Risk Profile（IMMUNE_OR_STATIC / PARAMETRIC_DYNAMIC / HIGHLY_COMPRESSED） | 时效衰减等级 | 印记/记忆卡的可复用时效分级，决定基线重注入时是否被剔除；GC 默认档为 `PARAMETRIC_DYNAMIC` | `repos/Langgraph/config/persistence_budget.py:GcConfig` |
| Level N Key | level_0 / level_1 / level_2 / level_3 key | 分层预算键 | 预算解析回退链：细键 → 粗键 → 冷启动种子（level_2）→ 默认；`policy_compiler` 的 `--layer` 决定卡来源层 | `repos/Langgraph/infra/budget/resolution.py` |
| L3 / tiered memory | Layered Memory（L3 user fact） | 三层记忆（用户级 L3） | 线程级（`session_id` = `thread_id`）/ 会话级（`runtime_memory`）/ 用户级（`tenant_id` + `user_id` 复合键归并） | `repos/Langgraph/config/persistence_budget.py:L3MemoryConfig` |
| RAG Middleware | Knowledge Retrieval-Augmented Generation Middleware | 知识检索增强中间件 | 把会话级 `runtime_memory` 与 L3 折叠事实渲染进 `rag_context` 供当轮推理使用 | `repos/Langgraph/graphs/state.py:MasterAgentState` |
| OCP | Open-Closed Principle | 开闭原则 | 用于指认预算项新增时须同时改 `BudgetCard`/`BudgetPayload`/`BudgetResolution`/`builder`/`policy_compiler` 的散弹式修改问题 | `repos/Langgraph/infra/budget/resolution.py` |
| Maturity Layer | gold / release / debug | 成熟度层 | 预算卡来源目录的层级，`DEFAULT_STAGES` 只读这三层，层外卡被过滤 | `repos/Langgraph/infra/budget/sources/wiki_card.py` |
| Intent / Route | Intent Catalog / Route Catalog | 意图目录 / 路由目录 | `intent_catalog.json` 负责意图分类（含快速规则）、`route_catalog.json` 负责分发目标与兜底计划 | `repos/Langgraph/config/intent_catalog.json` |
| Checkpoint | Thread Checkpoint | 线程检查点 | 断点恢复：`session_id` 直接作 `thread_id`，恢复时跳过已完成 `step_id`，不得清库重跑 | `repos/Langgraph/config/persistence_budget.py:CheckpointConfig` |

## 相关页面

- 术语落地到结构定义：[[repos/Langgraph/data-models]]
- 术语对应的硬性规则与违反后果：[[repos/Langgraph/constraints]]
- 术语对应的对外接口：[[repos/Langgraph/api-surface]]
- 仓级定位与分层：[[repos/Langgraph/overview]]、[[repos/Langgraph/architecture]]
