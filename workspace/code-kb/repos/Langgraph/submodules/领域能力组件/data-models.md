---
title: 领域能力组件 数据模型
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - components/planning/dispatcher.py:DagTaskDispatcher._budget_trace()
  - components/planning/dispatcher.py:DagTaskDispatcher._run_dag_batch()
  - components/internal_knowledge/__init__.py
  - components/reflection/budget_miner.py:mine_budget_card()
  - components/incident_triage/engine.py:TriageEnvelope
  - schemas/plan.py:ExecutionPlan
  - schemas/planning_events.py:BudgetUsageTrace
confidence: medium
status: active
---

# 数据模型：领域能力组件

> 本层的数据模型分四族：**编排气**（plan / step / 执行记录 / 预算轨迹）、**知识气**（问题 / 来源 / 管线信封 / 结果）、**反思气**（预算卡草稿）、**分诊气**（`TriageEnvelope`）。

## 一、编排气

### 1.1 计划与步骤（`schemas/plan.py`）

| 名称 | 说明 | 关键字段 |
|---|---|---|
| `ExecutionPlan` | 宏观规划产物 | `steps`（步骤集合）、`declared_complexity`（消费方与细键预算解析共用） |
| `PlanStep` | 单个 DAG 步骤 | 步骤 id、依赖关系（DAG 边）、载荷 |
| `StepExecutionRecord` | 单步执行记录 | `_run_dag_batch` 返回值的第一项：`Dict[int, StepExecutionRecord]` |

### 1.2 `BudgetUsageTrace`（`schemas/planning_events.py`，**反思的输入契约**）

由 `dispatcher._budget_trace(resolution, replan_count)` 构造，字段（顺序同构造调用）：

| 字段 | 来源 |
|---|---|
| `task_type` | 预算解析键 |
| `intent` | `RouteDecision.params['intent']` |
| `complexity` | `resolution.effective_complexity` |
| `max_rounds` | 解析结果 |
| `max_step_relays` | 解析结果 |
| `max_replans` | 解析结果 |
| `max_concurrency` | 解析结果 |
| `replans_used` | 运行期计数 |
| `relays_used` | `step_runner.relay_events` |
| `source` | 命中的预算来源层（level_0/1/2/3） |
| `card_id` | 命中的预算卡标识 |
| `policy_version` | 策略版本 |

> **纯数值、可离线确定性聚合**——这是反思「零 LLM 自由度」得以成立的前提。

### 1.3 接力与载荷

| 名称 | 归属 | 说明 |
|---|---|---|
| `StepRelayGovernor` | `components/planning/step_runner.py` | 接力治理器；`relay_handler` 处理交接；上限来自 `max_step_relays` |
| `StepPayloadManager(runtime_memory)` | `components/planning/step_payload.py` | 步骤载荷组装；持有 `RuntimeMemoryProtocol` 实现以便挂会话工作记忆 |
| `relay_events` | `DagStepRunner` 属性 | 已用接力次数，回填 `BudgetUsageTrace.relays_used` |
| `_run_dag_batch` 三元组 | `(Dict[int, StepExecutionRecord], Optional[str], List[str])` | 分别是 **步执行记录 / 错误串 / 已完成 id 列表** |

## 二、知识气（`components/internal_knowledge`）

`__init__.py` 导出的全部公开符号即本族的对外数据契约：

| 名称 | 类别 | 说明 |
|---|---|---|
| `InternalKnowledgeEngineProtocol` | Protocol | 引擎契约；含 `fast_retrieve(PipelineEnvelope) -> str` |
| `ResolveProblem` | Schema | 待解问题（“要解决什么”） |
| `SourceURI` / `SourceScheme` | Schema / 枚举 | 采集来源标识与协议（本地工作区 / 外部源等） |
| `PipelineEnvelope` | Schema | **管线信封**：一次采集/召回请求的载体，`knowledge_rag` 中间件构造它调 `fast_retrieve()` |
| `ResolutionOutcome` | Schema | 一次问题求解的结果 |
| `create_default_knowledge_engine()` | Factory | 引擎工厂（传入的 `llm_client` 必须支持异步非阻塞并发） |

### 异常族（双轨）

| 轨道 | 异常 | 处理方 |
|---|---|---|
| 系统轨（透传） | `ModelServiceUnavailableError`、`StructuredOutputError`、`RateLimitError`、`APITimeoutError` | 外层全局恢复节点（`recovery`） |
| 业务轨（阻断） | `KnowledgePipelineError(AgentBusinessError)`：工作区路径越界 / 缺失上下文 / 全源采集失败 | 本层语义终止，交由业务错误通道 |

### 记忆操作族（观察位 B）

| 名称 | 说明 |
|---|---|
| `MemoryOpRouter.dispatch()` | 记忆操作分发入口（同步工具链） |
| `memory/ops/*.handle_*()` | 各操作的具体处理器 |
| `memory/retention_gc.py` | **会话记忆条目**淘汰（≠ 会话目录级回收，见 [[repos/Langgraph/submodules/运行时治理与持久化/constrains]] K4） |

### 事件泵

| 回调 | 触发 |
|---|---|
| `on_task_verified_success()` | 任务验证成功事件 → 触发采集/沉淀 |
| `on_environment_alert()` | 环境告警事件 → 触发召回/记录 |

## 三、反思气

| 名称 | 说明 | 备注 |
|---|---|---|
| `BudgetCardDraft` | 预算卡草稿（`__init__` 导出） | 只写 debug 候选区（D5） |
| `mine_budget_card()` | **纯函数**：数值快照 → 草稿 | 零 LLM 自由度（D7） |
| `render_budget_card()` | 草稿 → 预算卡文本/wiki 卡 | 卡的 `maturity` / `sample_size` / `confidence` 是门禁字段（与 `infra/budget/sources/wiki_card.py` 的解析字段对齐） |
| `ReflectionAgent.reflect()` | 读数值快照 → 生成叙述 | 模型只叙述 |
| `on_task_verified_budget_reflection()` | 订阅 `TaskVerifiedSuccessEvent` | 副作用 import 注册（C5） |

## 四、分诊气

| 名称 | 说明 |
|---|---|
| `TriageEnvelope` | `TriageEngine.triage()` 的出参；三段 stage（`coarse_classify` → `kb_advisor` → `post_route_action`）依次填充 |
| `PluginRegistry("stage","stages")` | stage 插件注册表（与 `infra/observability` 的注册器同构思路，但为独立实现） |

## 五、数据流转

```mermaid
flowchart LR
    RD["RouteDecision.params['intent']"] -->|粗键信号| B1["BudgetResolver.resolve_for_intent"]
    B1 --> P1["planner.apply_budget(max_probe_rounds...)"]
    PLAN["ExecutionPlan.steps / declared_complexity"] -->|细键信号| B2["BudgetResolver.resolve_for_plan"]
    B2 --> P2["重建 semaphore / max_replans / max_step_relays / StepRelayGovernor"]
    P2 --> EXEC["_run_dag_batch → Dict[int, StepExecutionRecord] + 已完成 id 列表"]
    EXEC --> TRACE["BudgetUsageTrace（纯数值）"]
    TRACE -->|事件| REFL["mine_budget_card() → BudgetCardDraft"]
    REFL -->|debug 候选区| KBB["预算卡（下一轮 level_0/level_1 来源）"]
    PROB["ResolveProblem"] --> ENV["PipelineEnvelope"] --> KB["InternalKnowledgeEngine"] --> OUT["ResolutionOutcome / rag 文本"]
```

相关页面：[[repos/Langgraph/data-models]] · [[repos/Langgraph/submodules/领域能力组件/state-transition]] · [[repos/Langgraph/submodules/配置与预算治理/data-models]]
