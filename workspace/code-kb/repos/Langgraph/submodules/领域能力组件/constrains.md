---
title: 领域能力组件 约束与风险
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - components/internal_knowledge/__init__.py
  - components/reflection/__init__.py
  - components/routing/__init__.py
  - components/planning/dispatcher.py:DagTaskDispatcher
  - components/planning/step_runner.py:DagStepRunner
  - components/incident_triage/engine.py:TriageEngine
confidence: high
status: active
---

# 约束与风险：领域能力组件

> 本层的约束以**「调用契约」**为主（外部给小模块什么，小模块承诺什么），以及**若干「静默失效」型接线约定**（删一行 import、改一处 `target_node` 就会无声改变行为）。

## 硬约束（源码明文 / 文档串）

| 编号 | 约束 | 依据 | 违反后果 | 置信度 |
|---|---|---|---|---|
| **C1** | 传 `create_default_knowledge_engine(llm_client=...)` 的客户端**必须支持异步非阻塞并发调用** | `internal_knowledge/__init__.py` 调用契约① | 并发采集退化为串行，阻塞事件循环 | high |
| **C2** | **双轨异常**：模型/网络异常（`ModelServiceUnavailableError` / `StructuredOutputError` / `RateLimitError` / `APITimeoutError`）**直接透传**；业务阻断（工作区路径越界、缺失上下文、全源采集失败）抛 `KnowledgePipelineError`（继承 `AgentBusinessError`） | `internal_knowledge/__init__.py` 调用契约② | 包错类型会让全局恢复节点误判「系统故障」而重试不可恢复的业务阻断 | high |
| **C3** | 反思组件**零 LLM 自由度**：候选数值由纯函数 `mine_budget_card()` 从数值快照推导，模型只叙述不裁决 | `reflection/__init__.py` 原则①（D7） | 预算卡不可复现、不可离线验证 | high |
| **C4** | 反思产物**只写 debug 候选区**，晋升 gold/release 由三阶段治理规则把关 | `reflection/__init__.py` 原则②（D5） | 未验证的预算数值直接进权威源，行为漂移 | high |
| **C5** | 反思订阅者**以装饰器注册到事件总线**（`__init__` 副作用导入 `components.reflection.subscriber`） | `reflection/__init__.py` 原则③ | 删掉那行 import → 反思**静默**停止，无报错 | high |
| **C6** | 相位 1 粗键信号的**唯一来源**是 `RouteDecision.params['intent']`（D12） | `dispatcher._intent_of()` | 从别的字段取 intent 会与路由目录口径不一致 | high |
| **C7** | 预算收紧**只收紧不放开**：`max_worker_rounds` 优先取 18 项业务键，缺省回退 legacy `max_rounds` | `dispatcher._worker_rounds()` + 预算卡 policy | 缺省回退路径被删会导致旧配置失效 | high |
| **C8** | 单步执行**必须**经 `DagStepRunner`（含 `update_runtime()` 同步）；dispatcher 不再承担单步执行 | `dispatcher.py` 文件头注释 | 相位 2 收紧只更新 step_runner → 两边上限不一致 | high |
| **C9** | `_dispatch` 收到 `asyncio.CancelledError` **直接 return**（不记错误、不重试） | `dispatcher._run_dag_batch()` | 「用户取消」与「步骤失败」混为一谈会误触发重规划 | high |
| **C10** | 重规划必须传 `prior_completed`，保住已完成步骤 | `dispatcher._run_dag_batch()` | 已完成步骤被重跑，浪费预算且可能重复副作用 | high |
| **C11** | `components/routing/__init__.py` **只导出 `CatalogRouter`**（6 行） | `routing/__init__.py` | 新增门面符号必须改 `__init__`，否则装配层不可见 | high |
| **C12** | `TriageEngine.triage()` 的 stage 由 `PluginRegistry("stage","stages")` 驱动，顺序固定为 `coarse_classify → kb_advisor → post_route_action` | `incident_triage/engine.py` | 改 stage 名需同步注册表；顺序错乱会拿到空 envelope | medium |
| **C13** | `incident_triage` **不进 `config/route_catalog.json` 的 `target_node`**（当前只有 `general_chat_agent`×2 + `plan_solve_agent`） | 本轮 grep 核实 | 它不是图可达能力；若要接线必须同时改目录与内核解析分支 | high |

## 风险登记

| 编号 | 风险 | 触发条件 | 影响 | 缓解 | 置信度 |
|---|---|---|---|---|---|
| **D1** | **文档漂移**：`docs/spec/**` 多处引用 `components/agents/knowledge_agent.py`，该文件**在仓库中不存在** | 照抄 SPEC 建页或接线 | 依据失效文档做设计 → 找不到类、接口对不上 | 一律以源码为证据；已记入 `/code-kb/log.md` 证据口径约定 | high |
| **D2** | 相位 2 重建对象导致「陈旧引用」 | 外部缓存了 `_semaphore` / `_max_replans` | 上限不一致，并发失控 | 只经 `update_runtime()` 读最新值 | medium |
| **D3** | 反思闭环污染 | debug 候选区卡被手工搬进 `gold/` 或 `release/` | 未验证数值成为权威预算 | 三阶段治理规则 + 卡面 `maturity` 字段校验 | medium |
| **D4** | 事件泵与幂等 | `on_task_verified_success()` 被重复投递 | 知识重复采集、存储膨胀 | 触发器粒度与去重键需在 deep-dive 阶段核实（本轮未读实现体，`confidence: medium`） | medium |
| **D5** | 同名 GC 误用 | 把 `internal_knowledge/memory/retention_gc.py` 与会话目录级 `infra/maintenance/session_gc.py` 混淆 | 误删整会话目录 | 命名上标清「记忆条目级 / 目录级」 | high |
| **D6** | `incident_triage` 死代码化 | 长期不接线 | 三段分诊流水线与测试成为维护负担 | 要么接线（改 `target_node`），要么在文档标注为「库级能力」 | high |
| **D7** | 代理池注册时序 | `register_generic_pool_workers()` 晚于首次 `AgentResolverProtocol` 解析 | 解析不到 worker，运行期才失败 | 固定在装配阶段注册（`05_planning_pipe`） | medium |
| **D8** | dispatcher 参数不匹配（跨子模块疑点） | `app/container.py::_build_graph_middlewares` 只有 4 个形参却传入 `memory_recall_top_k=`（Step #2 登记的疑点，**本子模块范围内未复核**） | 按当前源码会抛 `TypeError` | 归 [[repos/Langgraph/submodules/装配与接入网关/constrains]] 与全仓 [[repos/Langgraph/constraints]] | medium |

## 待复核清单

1. `components/intent/**` 与 `components/recovery/**` 的具体类名与方法签名（本页仅按节点工厂与候选流定性，`confidence: medium`）。
2. `components/internal_knowledge/{acquisition,organization,storage}/**` 的实现体（本页只到门面层）。
3. `components/internal_knowledge/bus_subscriber.py` 的订阅注册方式与幂等策略。
4. `components/planning/step_runner.py` 中 `StepRelayGovernor.relay_handler` 的交接数据结构。
5. `components/incident_triage/engine.py` 的 `TriageEnvelope` 字段清单。

相关页面：[[repos/Langgraph/constraints]] · [[repos/Langgraph/submodules/领域能力组件/state-transition]] · [[repos/Langgraph/submodules/领域能力组件/data-models]]
