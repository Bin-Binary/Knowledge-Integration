---
title: 领域能力组件 对外接口
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - components/routing/__init__.py:CatalogRouter
  - components/routing/router.py:CatalogRouter
  - components/planning/plan_solve_agent.py:PlanAndSolveAgent.run()
  - components/planning/dispatcher.py:DagTaskDispatcher
  - components/planning/dispatcher.py:DagTaskDispatcher._apply_phase_one_budget()
  - components/planning/dispatcher.py:DagTaskDispatcher._apply_phase_two_budget()
  - components/planning/dispatcher.py:DagTaskDispatcher._run_dag_batch()
  - components/planning/dispatcher.py:DagTaskDispatcher._budget_trace()
  - components/planning/step_runner.py:DagStepRunner
  - components/planning/step_runner.py:StepRelayGovernor
  - components/planning/step_payload.py:StepPayloadManager
  - components/agents/generic_workers.py:register_generic_pool_workers()
  - components/internal_knowledge/factory.py:create_default_knowledge_engine()
  - components/internal_knowledge/memory/router.py:MemoryOpRouter.dispatch()
  - components/internal_knowledge/bus_subscriber.py:on_task_verified_success()
  - components/internal_knowledge/bus_subscriber.py:on_environment_alert()
  - components/reflection/agent.py:ReflectionAgent.reflect()
  - components/reflection/budget_miner.py:mine_budget_card()
  - components/reflection/subscriber.py:on_task_verified_budget_reflection()
  - components/incident_triage/engine.py:TriageEngine.triage()
confidence: high
status: active
---

# 接口：领域能力组件

> 本子模块的对外面有**三种形态**：①被节点工厂调用的**算法门面**（intent / routing / recovery / plan_solve_agent）；②被中间件与工具层调用的**引擎门面**（`InternalKnowledgeEngineProtocol`）；③**事件/纯函数出口**（反思 subscriber + `mine_budget_card`、知识泵 subscriber）。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `CatalogRouter` | 类（`components/routing/__init__.py` **只导出这一个符号**） | 按路由目录匹配产出 `RouteDecision` | 意图/上下文 + 目录配置 | `RouteDecision`（含 `target_node` / `params['intent']`） | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `PlanAndSolveAgent.run()` | 规划门面（候选流 8 入口） | 宏观规划 + DAG 并发编排执行；实现 `PlannerProtocol`，并（满足 `BudgetAwarePlannerProtocol` 时）接受 `apply_budget(max_rounds=, max_concurrency=, max_probe_obs_chars=, max_context_bytes=)` | 意图/上下文/决策 | `ExecutionPlan`（`schemas.plan`） | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| `DagTaskDispatcher(...)` | `DagTaskDispatcher(*, planner: PlannerProtocol, resolver: AgentResolverProtocol, runtime_memory=None, event_bus=None, max_concurrency=4, max_replans=3, max_step_relays=3, budget_resolver=None)` | 宏观编排中枢：拓扑派发 / 检查点恢复 / 重规划 | 见左（全 keyword-only） | 实例 | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `_apply_phase_one_budget()` | `(intent)` | 相位 1 收紧：`budget.resolve_for_intent(intent)` → 若 planner 满足 `BudgetAwarePlannerProtocol` 则 `apply_budget(max_rounds=resolution.value("max_probe_rounds", resolution.max_rounds), …)` | `intent`（**唯一来源**是 `RouteDecision.params['intent']`） | 无（副作用：planner 预算） | 见 [[repos/Langgraph/submodules/领域能力组件/data-models]] |
| `_apply_phase_two_budget()` | `(intent, plan)` | 相位 2 收紧：`budget.resolve_for_plan(intent=, plan=)` → **即时重建** `_semaphore` / `_max_replans` / `_max_step_relays` / `StepRelayGovernor` → `step_runner.update_runtime(relay_governor=, max_worker_rounds=)` | `intent` + `ExecutionPlan` | 无（副作用：运行期上限） | 同上 |
| `_worker_rounds()` | `(resolution)` | **18 项业务键优先**：取 `resolution.value("max_worker_rounds", resolution.max_rounds)`，缺省回退 legacy `max_rounds` | `BudgetResolution` | `int` | — |
| `_budget_trace()` | `(resolution, replan_count) -> BudgetUsageTrace` | 反思输入：`BudgetUsageTrace(task_type, intent, complexity=resolution.effective_complexity, max_rounds, max_step_relays, max_replans, max_concurrency, replans_used, relays_used=step_runner.relay_events, source, card_id, policy_version)`——**纯数值，可离线确定性聚合** | 预算解析 + 重规划次数 | `BudgetUsageTrace` | [[repos/Langgraph/submodules/领域能力组件/data-models]] |
| `_run_dag_batch(...)` | `(plan, status_map, base_context, base_decision, active_ids, prior_completed=None) -> tuple[Dict[int, StepExecutionRecord], Optional[str], List[str]]` | 单批 DAG 并发执行；`completed = dict(prior_completed or {})` 实现**重规划断点续传**；内部 `abort_event = asyncio.Event()`，`_dispatch` 捕获 `asyncio.CancelledError` 后直接 return | 见左 | 步执行记录表 / 错误串 / 已完成 id 列表 | — |
| `DagStepRunner` | 单步执行器；`update_runtime(relay_governor=, max_worker_rounds=)`；属性 `relay_events` | 单步执行与打断恢复（**单步执行已从 dispatcher 下沉至此**） | — | — | — |
| `StepRelayGovernor` | 接力治理器（`relay_handler`） | 单步接力计数与上限判定（`max_step_relays`） | — | — | — |
| `StepPayloadManager` | `StepPayloadManager(runtime_memory)` | 步骤载荷组装（可注入会话工作记忆） | — | — | — |
| `register_generic_pool_workers()` | 池化 worker 注册函数（候选流 11 入口） | 向代理注册表注册通用子代理池，供 `AgentResolverProtocol` 解析 | — | — | [[repos/Langgraph/submodules/领域能力组件/state-transition]] |
| `create_default_knowledge_engine()` | `create_default_knowledge_engine(llm_client=...)` | 同构知识引擎工厂（`__init__` 导出） | **`llm_client` 必须支持异步非阻塞并发调用**（`__init__` 调用契约①） | `InternalKnowledgeEngineProtocol` 实现 | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `InternalKnowledgeEngineProtocol.fast_retrieve()` | `fast_retrieve(PipelineEnvelope(...))` → `rag_text` | 只读快召回，被 `knowledge_rag` 中间件按 `max_iterations=1` 调用 | `PipelineEnvelope` | `str`（`rag_context` 素材） | [[repos/Langgraph/submodules/图中间件管线/api-both]] |
| `MemoryOpRouter.dispatch()` | 记忆操作分发（观察位 B） | 把记忆工具调用分发到 `memory/ops/*.handle_*()`（**同步工具链**，非事件） | 操作名 + 参数 | 操作结果 | — |
| `on_task_verified_success()` / `on_environment_alert()` | 事件订阅回调（`bus_subscriber.py`） | 知识泵：任务成功 → 触发采集/沉淀；环境告警 → 触发召回/记录 | 事件对象 | — | — |
| `ReflectionAgent.reflect()` | 反思门面 | 读 `BudgetUsageTrace`（数值快照）→ 生成叙述 | 数值快照 | `BudgetCardDraft` | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| `mine_budget_card()` | **纯函数**（`budget_miner.py`） | 从数值快照候选值挖掘预算卡（**零 LLM 自由度**：模型不裁决数值） | 数值快照 | `BudgetCardDraft` | — |
| `render_budget_card()` | 渲染函数 | 把 `BudgetCardDraft` 渲染成预算卡文本/wiki 卡 | `BudgetCardDraft` | `str` | — |
| `on_task_verified_budget_reflection()` | 事件订阅回调（`subscriber.py`，由 `components.reflection.__init__` 的**副作用 import 注册**） | 订阅 `TaskVerifiedSuccessEvent` 触发反思 | 事件对象 | — | — |
| `TriageEngine.triage()` | 库级入口（**图不可达**） | `PluginRegistry("stage","stages")` 驱动 `coarse_classify → kb_advisor → post_route_action` 三段流水线 | 告警原文/上下文 | `TriageEnvelope` | [[repos/Langgraph/submodules/领域能力组件/data-models]] |

> **异常契约（`components/internal_knowledge/__init__.py` 明文，调用契约②）**：**双轨异常**——底层模型/网络异常（`ModelServiceUnavailableError` / `StructuredOutputError` / `RateLimitError` / `APITimeoutError`）**直接透传**，由外层全局恢复节点处理；知识库**业务阻断**（工作区路径越界、缺失上下文、全源采集失败）抛 `KnowledgePipelineError`（继承 `AgentBusinessError`）。
> **并发契约（调用契约①）**：传入 `create_default_knowledge_engine(llm_client=...)` 的客户端**必须支持异步非阻塞并发调用**，否则知识引擎的并发采集会阻塞事件循环。

## 调用方

**本仓调用方:**

- [[repos/Langgraph/submodules/图编排内核/overview]]：`create_intent_node()` / `create_routing_node()` / `create_recovery_node()` 把本层算法适配成图节点；`execution` 节点按 `RouteDecision.target_node` 解析到 `general_chat_agent` / `plan_solve_agent`。
- [[repos/Langgraph/submodules/图中间件管线/overview]]：`KnowledgeRagMiddleware` 调 `fast_retrieve()`；`MemoryCommitMiddleware` 调记忆提交契约实现。
- [[repos/Langgraph/submodules/装配与接入网关/overview]]：`app/container.py` 与 `app/assembly/stages/05_planning_pipe` 组装 planner / dispatcher / 代理注册表 / 知识引擎。
- [[repos/Langgraph/submodules/运行时治理与持久化/overview]]：反思 `subscriber` 经 `AsyncEventBus` 被 `infra/event_bus` 派发；`TaskVerifiedSuccessEvent` 的生产点在 `dispatcher`（`schemas.planning_events`）。

**跨仓调用方:** 无直接调用。对外可见面为 [[repos/Langgraph/api-surface]] 的会话接口；`/v1/ops/observability/{inspect,report}` 属运维面。

**未被调用的接口（重要）**: `TriageEngine.triage()` 在本仓仅被 `tests/test_incident_triage.py` 引用，`graphs/**`、`app/**` 均 0 命中，`config/route_catalog.json` 的 `target_node` 也不含分诊（本轮 grep 核实，`confidence: high`）。它是一个**已实现但未接线**的库级能力。
