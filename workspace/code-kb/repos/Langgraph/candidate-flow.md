---
title: Langgraph 流程候选清单
type: candidate
repo: Langgraph
created: 2026-12-17
updated: 2026-12-17
confidence: high
status: active
sources:
  - repos/Langgraph/main.py:start_server()
  - repos/Langgraph/api/server.py:create_app()
  - repos/Langgraph/api/server.py:lifespan()
  - repos/Langgraph/api/server.py:chat_turn_endpoint()
  - repos/Langgraph/api/server.py:chat_stream_endpoint()
  - repos/Langgraph/api/ops_router.py
  - repos/Langgraph/app/application.py:AgentApplication.from_config_files()
  - repos/Langgraph/app/application.py:AgentApplication.ainvoke_turn()
  - repos/Langgraph/app/application.py:AgentApplication.astream_turn()
  - repos/Langgraph/app/container.py:assemble_dual_graphs()
  - repos/Langgraph/app/container.py:_build_graph_middlewares()
  - repos/Langgraph/app/assembly/stages/04_agents_pool.py:assemble_agents_and_pool()
  - repos/Langgraph/app/assembly/stages/05_planning_pipe.py:assemble_planning_pipeline()
  - repos/Langgraph/graphs/master_graph.py:build_master_agent_graph()
  - repos/Langgraph/graphs/master_graph.py:_route_after_recovery()
  - repos/Langgraph/graphs/execution_graph.py:create_execution_node()
  - repos/Langgraph/graphs/execution_graph.py:create_streaming_execution_node()
  - repos/Langgraph/graphs/intent_graph.py:create_intent_node()
  - repos/Langgraph/graphs/routing_graph.py:create_routing_node()
  - repos/Langgraph/graphs/recovery_graph.py:create_recovery_node()
  - repos/Langgraph/components/routing/router.py
  - repos/Langgraph/components/planning/plan_solve_agent.py:PlanAndSolveAgent.run()
  - repos/Langgraph/components/planning/dispatcher.py:DagTaskDispatcher.execute()
  - repos/Langgraph/components/planning/dispatcher.py:DagTaskDispatcher._restore_state()
  - repos/Langgraph/components/planning/dispatcher.py:_apply_phase_one_budget()
  - repos/Langgraph/components/planning/dispatcher.py:_apply_phase_two_budget()
  - repos/Langgraph/components/planning/step_payload.py:StepPayloadManager.load_checkpoints()
  - repos/Langgraph/components/agents/generic_workers.py:register_generic_pool_workers()
  - repos/Langgraph/components/agents/generic_workers.py:GenericPoolWorkerAdapter.stream()
  - repos/Langgraph/infra/deepagent/pool.py:DeepAgentPool.execute()
  - repos/Langgraph/infra/budget/builder.py:resolve_for_intent()
  - repos/Langgraph/infra/budget/builder.py:resolve_for_plan()
  - repos/Langgraph/infra/maintenance/session_gc.py:build_session_gc()
  - repos/Langgraph/infra/maintenance/scheduler.py:GcScheduler
  - repos/Langgraph/components/incident_triage/engine.py:TriageEngine.triage()
  - repos/Langgraph/components/internal_knowledge/memory/router.py:MemoryOpRouter.dispatch()
  - repos/Langgraph/components/reflection/subscriber.py:on_task_verified_budget_reflection()
---

# Langgraph 已识别流程清单

> 全量流程追踪清单，**deep-dive 的唯一追踪表**。ingest 把所有识别到的流程写入本表，并按分析顺序串行 deep-analysis；本表记录入口证据、排序依据与完成状态。后续任何深挖**不得另建清单**，新发现的流程一律追加到本表并取下一个分析顺序号。

## 登记规则

| 项 | 约定 |
|---|---|
| 分析顺序 | 连续数字 1..12，只决定 deep-dive 执行先后，不代表重要度或代码量排名 |
| 状态列 | 初始一律 `待深挖`。一个 flow 只有两种状态 —— 登记在清单（`待深挖`），或 `flows/{topic}/` 六件套落盘后把状态列翻为完成态（**完成态字面量＝`已深挖`**）。**翻状态必须逐行核对磁盘六件套存在性，禁止只敲状态不核文件**；否则 `tracksAllComplete` 闸门会误判为已收敛。本表 12 行已于 2026-12-17 逐行核文件后统一翻转，核验记录见文末「状态列翻转与六件核验记录」 |
| 证据链 | 三段式 `注册 → 分发 → 实现`，符号统一写作 `repos/Langgraph/path:func()`，**不带行号** |
| 可达性 | `target` = 由配置/图路由显式可达；`unknown` = 无图路由、仅库级或测试可达 |
| 浅流程页 | 不生成。一个 flow 的产出只能是清单里的一行，或 `flows/{topic}/` 六件套 |
| 双链 | 本页为追踪表；`flows/` 六件套已全量落盘后，正文以「深挖落点索引」小节为每条流程建立入口锚点链（主干流程 / 自查报告），反向链由各 flows 页的 `candidate-flow` 引用构成 |
| 规模 | 主清单 12 条；另有 3 条观察位不占清单行（见文末），由 deep-dive 自决是否升格 |

## Deep Analysis 流程清单

| 分析顺序 | 流程名称 | 入口/接口 | 触发方式 | 涉及仓库/模块 | 是否跨消息边界 | 风险等级 | 推荐原因 | 证据链 | 可达性 | confidence | 状态 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 服务进程启动与双图装配 | `main.py:start_server()` | 进程启动（uvicorn 拉起 `api.server:app`） | api / app / app.assembly | 否 | 中 | 全流程的装配前置：同步图与流式图、检查点绑定、依赖容器都在这条链上定型 | 注册 `api/server.py:create_app()` → 分发 `api/server.py:lifespan()` → 实现 `app/application.py:AgentApplication.from_config_files()`、`app/container.py:assemble_dual_graphs()`、`app/assembly/stages/05_planning_pipe.py:assemble_planning_pipeline()` | target | high | 已深挖 |
| 2 | 主控状态图 4+1 拓扑与非流式单轮问答 | `api/server.py:chat_turn_endpoint()` | HTTP 请求（同步单轮问答） | api / app / graphs | 否 | 高 | 4+1 主图与四条条件边的主链骨架，序 4~7 的节点流都挂在它上面 | 注册 `api/server.py:chat_turn_endpoint()` → 分发 `app/application.py:AgentApplication.ainvoke_turn()` / `_prepare_turn()` → 实现 `graphs/master_graph.py:build_master_agent_graph()`、`graphs/execution_graph.py:create_execution_node()` | target | high | 已深挖 |
| 3 | SSE 流式问答与事件泵 | `api/server.py:chat_stream_endpoint()` | HTTP 请求（SSE 流） | api / app / graphs / components.agents | 否（单进程内，仅 HTTP 分帧） | 高 | 对外第二个可见面：同一依赖图的流式执行与事件协议（token/step/approval_required/done/error） | 注册 `api/server.py:chat_stream_endpoint()` → 分发 `app/application.py:AgentApplication.astream_turn()` → 实现 `graphs/execution_graph.py:create_streaming_execution_node()`（`get_stream_writer()`）、`components/agents/generic_workers.py:GenericPoolWorkerAdapter.stream()` | target | high | 已深挖 |
| 4 | 图级洋葱中间件管线（入口段 / 执行段） | `app/container.py:_build_graph_middlewares()` | 装配期注入，随序 2/3 每次调用触发 | app / graphs | 否 | 中 | 改写执行节点输入输出契约的横切面，审批中断走 `__interrupt__` | 注册 `app/container.py:_build_graph_middlewares()` → 分发 `graphs/master_graph.py:build_master_agent_graph()` 的 `compose_middlewares()` → 实现 `ContextGuardMiddleware`（entry）、`MemoryCommitMiddleware` / `RouteApprovalMiddleware` / `KnowledgeRagMiddleware`（execution） | target | high | 已深挖 |
| 5 | 意图识别节点链路 | `graphs/intent_graph.py:create_intent_node()` | 图节点调用（主图第 1 站） | graphs / components.intent | 否 | 中 | 失败上下文与恢复契约的第一个生产者，序 7 直接消费它写下的 `failure_context` | 注册 `graphs/master_graph.py:INTENT_NODE` → 分发 `graphs/intent_graph.py:create_intent_node()` → 实现 `intent_recognition_node()` 内的 `recognizer.recognize(context)` 与 `map_exception(..., failed_stage="intent_recognition", target_schema_name="IntentResult")` | target | high | 已深挖 |
| 6 | 路由决策节点链路 | `graphs/routing_graph.py:create_routing_node()` | 图节点调用（主图第 2 站） | graphs / components.routing | 否 | 中 | 产出 `RouteDecision.target_node`，是「流程是否可达」的判据来源 | 注册 `graphs/master_graph.py:ROUTING_NODE` → 分发 `graphs/routing_graph.py:create_routing_node()` → 实现 `components/routing/router.py` 的 `dispatch(context, intent_result)`（目录校验自 `config/route_catalog.json`） | target | high | 已深挖 |
| 7 | 失败自愈与恢复重放回路 | `graphs/recovery_graph.py:create_recovery_node()` | 条件边触发（任一阶段失败） | graphs / components.recovery | 否 | 高 | 四条条件边里唯一有回跳的边：阶段回填、失败节点前缀归一化、终局兜底 | 注册 `graphs/master_graph.py:_route_after_recovery()` → 分发 `graphs/recovery_graph.py:create_recovery_node()` → 实现 `recovery_manager.handle_failure(failure_ctx)` 与 `DEFAULT_STAGE_RESTORE_MAP` 的阶段回填 | target | high | 已深挖 |
| 8 | 宏观规划与 DAG 并发编排执行 | `components/planning/plan_solve_agent.py:PlanAndSolveAgent.run()` | 图节点调用（路由目标 `plan_solve_agent`） | components.planning / infra.deepagent | 是（成功时向事件总线发 `TaskVerifiedSuccessEvent`） | 高 | 核心编排深水区，`规划 → 并发 DAG → 重规划` 完整生命周期与 `AgentResponse` 出参契约 | 注册 `app/assembly/stages/05_planning_pipe.py:assemble_planning_pipeline()` → 分发 `components/planning/dispatcher.py:DagTaskDispatcher.execute()` → 实现 `_run_dag_batch()`、`_step_runner.execute_step()`、失败分支 `replan()` | target | high | 已深挖 |
| 9 | 检查点断点恢复与续跑 | `components/planning/dispatcher.py:DagTaskDispatcher._restore_state()` | DAG 执行前的恢复相位（同 `session_id` 复用即触发） | components.planning / graphs | 否 | 中 | `session_id` 即 `thread_id` 的恢复语义，是「跳过已完成步骤」行为的直接依据 | 注册 `components/planning/dispatcher.py:DagTaskDispatcher.execute()` → 分发 `_restore_state()` → 实现 `components/planning/step_payload.py:StepPayloadManager.load_checkpoints(session_id, step_ids)`（已恢复步置 `completed`，`_run_dag_batch` 的 `prior_completed` 使其跳过） | target | high | 已深挖 |
| 10 | 预算两层解析与运行期收紧 | `components/planning/dispatcher.py:_apply_phase_one_budget()` | DAG 执行内的两个相位（规划前 / 规划后） | components.planning / infra.budget | 否 | 中 | 「粗键→细键、只收紧不放开」的双层预算解析，运行期轮次天花板由它决定 | 注册 `infra/budget/builder.py:resolve_for_intent(intent)`（相位 1） → 分发 `dispatcher.py:_apply_phase_two_budget()` → 实现 `infra/budget/builder.py:resolve_for_plan(*, intent, plan)` → `_worker_rounds()` → `StepRelayGovernor` 重建 / `StepRunner.update_runtime()` | target | high | 已深挖 |
| 11 | 池化通用子代理执行链 | `components/agents/generic_workers.py:register_generic_pool_workers()` | 装配期注册 + 每个子步骤执行时调用 | components.agents / infra.deepagent | 否 | 中 | 序 8 / 序 10 的下游叶子：池化执行与轮次上限透传在此收口 | 注册 `app/assembly/stages/04_agents_pool.py:assemble_agents_and_pool()` → 分发 `components/agents/generic_workers.py:GenericPoolWorkerAdapter.run()` → 实现 `infra/deepagent/pool.py:DeepAgentPool.execute(agent_id, context, extra_system_blocks)` | target | high | 已深挖 |
| 12 | 运行期数据治理与遥测（GC / L3 画像折叠 / 观测巡检） | `api/server.py:lifespan()` | 进程生命周期（cron 调度）+ ops HTTP 入口 | api / infra.maintenance / infra.memory | 否 | 低 | 与业务主链正交的运行期治理：会话回收、L3 画像折叠、观测巡检 | 注册 `api/server.py:lifespan()` → 分发 `infra/maintenance/session_gc.py:build_session_gc()`、`infra/maintenance/scheduler.py:GcScheduler` → 实现 `app/container.py:build_user_memory_store()` 的 `l3_store.run()` 折叠、`api/ops_router.py` 的 `/v1/ops/observability/{inspect,report}` | target | medium | 已深挖 |

**清单汇总**：12 条流程，分析顺序 1~12 连续，状态列 **12/12 为 `已深挖`**（`flows/` 六件套实测 72 篇＝12 目录×6，逐行核验记录见文末）；观察位 3 条（A1~A3）未升格，不占清单行。

## 排序依据

1. **先拓扑后链路**：序 2（4+1 主图）先于序 5/6/7（三个节点流），因为四条条件边是后者的编排骨架。
2. **主链连续**：1 → 2 → 3 覆盖「启动 / 同步 / 流式」三个对外可见面，一次吃透 `_prepare_turn` 与同步图、流式图共享同一依赖却编译两次的差异。
3. **横切面紧随主干**：序 4（中间件）与序 7（恢复回路）必须在序 2 之后、序 8 之前 —— 两者都改写执行节点的输入输出契约。
4. **编排深水区成组**：序 8（DAG 编排）→ 序 9（断点恢复）→ 序 10（预算）共享 `DagTaskDispatcher` 实例与 `status_map` / `completed` 结构，连续深挖避免反复重扫同一文件。
5. **末端适配与治理**：序 11 是序 8/10 的下游叶子；序 12 与业务主链正交，放最后收尾。

**建议分批**（deep-dive 可 4 批 × 3 条）：`[1,2,3]` / `[4,5,6]` / `[7,8,9]` / `[10,11,12]`。

## 过滤与合并说明（为何清单是 12 条而不是更多）

### 已折叠为噪声，不单独成流程

- **常量族**：`graphs/master_graph.py` 的 `INTENT_NODE` / `ROUTING_NODE` / `EXECUTION_NODE` / `RECOVERY_NODE`、`DEFAULT_MAX_RECOVERY_ATTEMPTS`、`DEFAULT_STAGE_RESTORE_MAP`，以及 `graphs/execution_graph.py` 的 `_unpack_execution_inputs` / `_pack_execution_updates` —— 节点名与状态打包常量，已折叠进序 2 / 序 7。
- **同质条件边合并**：`_route_after_intent` / `_route_after_routing` / `_route_after_execution` / `_route_after_recovery` 四条条件边不各占一行，归入序 2（主链）与序 7（恢复分支）。
- **节点工厂同质合并**：`create_execution_node` 与 `create_streaming_execution_node` 分别归入序 2 与序 3，不单列「执行节点工厂」。
- **同步/异步入口合并**：`invoke_turn` 与 `ainvoke_turn` 共用 `_prepare_turn`，仅同步异步差异，归并进序 2。
- **相位合并**：`_apply_phase_one_budget` / `_apply_phase_two_budget` / `_apply_worker_budget` 合并为序 10 一条（同一条预算生命周期的两拍）。
- **注册+执行合并**：`register_generic_pool_workers` 与 `GenericPoolWorkerAdapter.run` 合并为序 11（同属池化适配链）。
- **数据模型/基础设施不列流程**：`graphs/state.py` 的 `MasterAgentState` 字段族、图编译器与守卫均不作流程候选，下沉到 submodule / data-models 页。

### 观察位（不占清单行，deep-dive 自决是否升格为第 13~15 条）

| 观察位 | 候选流程名 | 入口证据 | 定性结论 | 处置 |
|---|---|---|---|---|
| A1 | 故障分诊多阶段流水线 | `components/incident_triage/engine.py:TriageEngine.triage(raw_log, incident_id, source)` | **非图可达**：`config/route_catalog.json` 的 `target_node` 仅 `general_chat_agent`×2 与 `plan_solve_agent`；`graphs/**` 与 `app/**` 对 `incident_triage` 均 0 命中；仅 `tests/test_incident_triage.py` 引用。三段插件流水线 `coarse_classify → kb_advisor → post_route_action`（`PluginRegistry("stage","stages")`），出参 `TriageEnvelope` | 库级入口、测试驱动，可作为可选第 13 条（小规模）；无论是否开六件套，`TriageEnvelope` 与阶段契约都应进 `global/contracts` 与 submodule 页 |
| A2 | 记忆操作同步工具分发链 | `components/internal_knowledge/memory/router.py:MemoryOpRouter.dispatch()` → `memory/ops/*.handle_*()` | 同目录的 `memory/bus_subscriber.py:on_task_verified_success()` / `on_environment_alert()` 是**事件驱动泵**，不列流程；但 `dispatch()` → `store_op` / `search_read_op` / `checkpoint_op` / `promote_op` / `user_fact_op` / `session_meta_op` 是被调用方同步触发的横切面 | 支撑型横切面，可选第 14 条；其数据结构（`MemoryOpContext`、`UserFoldReport`、`LocalMarkdownStorage`）必须进 submodule / data-models 页 |
| A3 | 反思与预算卡挖掘回路 | `components/reflection/subscriber.py:on_task_verified_budget_reflection()` → `agent.py:ReflectionAgent.reflect()` → `budget_miner.py:mine_budget_card()` | 订阅 `TaskVerifiedSuccessEvent` 的事件回路，触发源是总线事件而非请求入口，不列同步流程；但它是**序 10 预算卡的上游生产者**（运行后反向改写 `budget_policy`） | 可选第 15 条；deep-dive 序 10 时必须交叉引用此回路，否则预算流程的闭环叙述不完整 |

## 闸门与留痕

- **本文件即 stage 3（candidate-flows）的唯一 `exists` 闸门产物**，路径 `repos/Langgraph/candidate-flow.md`。
- stage 9（deep-dive）闸门 `tracksAllComplete` 读本表的**状态列**：12 行状态列全部翻为完成态，且 `flows/{topic}/` 六件套落盘（调用树 / 主干流程 / 分支主题 / 跨边界数据流 / 数据结构 / 自查报告）方可通过。
- 升格观察位 A1~A3 时，追加为分析顺序 13~15 的新行并保持 `待深挖` 初始态；不升格则保持本表 12 行，其契约与数据结构由 submodule / contracts 页承载。
- confidence 说明：12 条均 `high`（入口与主干符号已逐一在源码核实）；序 12 为 `medium`（`infra/maintenance` 与 `infra/memory` 内部实现体尚未逐行读过，证据来自调用方一侧的 lifespan 与工厂调用点），deep-dive 时需补齐实现侧证据。

## 深挖落点索引（六件套）

> 六件套固定文件名：`调用树` / `主干流程` / `分支主题` / `跨边界数据流` / `数据结构` / `自查报告`。下表每条流程只列两篇入口锚点（主干流程 / 自查报告），其余四篇同目录可达。**链接一律按磁盘目录名**（见下方「名称对账」）。

| 分析顺序 | 流程名称（表内） | 磁盘目录 | 入口锚点 |
|---|---|---|---|
| 1 | 服务进程启动与双图装配 | `flows/服务进程启动与双图装配/` | [[repos/Langgraph/flows/服务进程启动与双图装配/主干流程]] ｜ [[repos/Langgraph/flows/服务进程启动与双图装配/自查报告]] |
| 2 | 主控状态图 4+1 拓扑与非流式单轮问答 | `flows/主控状态图4+1拓扑与非流式单轮问答/` | [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程]] ｜ [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/自查报告]] |
| 3 | SSE 流式问答与事件泵 | `flows/SSE流式问答与事件泵/` | [[repos/Langgraph/flows/SSE流式问答与事件泵/主干流程]] ｜ [[repos/Langgraph/flows/SSE流式问答与事件泵/自查报告]] |
| 4 | 图级洋葱中间件管线（入口段 / 执行段） | `flows/图级洋葱中间件管线/` | [[repos/Langgraph/flows/图级洋葱中间件管线/主干流程]] ｜ [[repos/Langgraph/flows/图级洋葱中间件管线/自查报告]] |
| 5 | 意图识别节点链路 | `flows/意图识别节点链路/` | [[repos/Langgraph/flows/意图识别节点链路/主干流程]] ｜ [[repos/Langgraph/flows/意图识别节点链路/自查报告]] |
| 6 | 路由决策节点链路 | `flows/路由决策节点链路/` | [[repos/Langgraph/flows/路由决策节点链路/主干流程]] ｜ [[repos/Langgraph/flows/路由决策节点链路/自查报告]] |
| 7 | 失败自愈与恢复重放回路 | `flows/失败自愈与恢复重放回路/` | [[repos/Langgraph/flows/失败自愈与恢复重放回路/主干流程]] ｜ [[repos/Langgraph/flows/失败自愈与恢复重放回路/自查报告]] |
| 8 | 宏观规划与 DAG 并发编排执行 | `flows/宏观规划与 DAG 并发编排执行/` | [[repos/Langgraph/flows/宏观规划与 DAG 并发编排执行/主干流程]] ｜ [[repos/Langgraph/flows/宏观规划与 DAG 并发编排执行/自查报告]] |
| 9 | 检查点断点恢复与续跑 | `flows/检查点断点恢复与续跑/` | [[repos/Langgraph/flows/检查点断点恢复与续跑/主干流程]] ｜ [[repos/Langgraph/flows/检查点断点恢复与续跑/自查报告]] |
| 10 | 预算两层解析与运行期收紧 | `flows/预算两层解析与运行期收紧/` | [[repos/Langgraph/flows/预算两层解析与运行期收紧/主干流程]] ｜ [[repos/Langgraph/flows/预算两层解析与运行期收紧/自查报告]] |
| 11 | 池化通用子代理执行链 | `flows/池化通用子代理执行链/` | [[repos/Langgraph/flows/池化通用子代理执行链/主干流程]] ｜ [[repos/Langgraph/flows/池化通用子代理执行链/自查报告]] |
| 12 | 运行期数据治理与遥测（GC / L3 画像折叠 / 观测巡检） | `flows/运行期数据治理与遥测/` | [[repos/Langgraph/flows/运行期数据治理与遥测/主干流程]] ｜ [[repos/Langgraph/flows/运行期数据治理与遥测/自查报告]] |

> **链法说明**：本表 wikilink 一律**不加 `\|` 别名**（同库既有惯例：单元格内多条链接用全角 `｜` 分隔），确保机械链接解析器按原样路径命中原文件；链接目标一律用**磁盘目录名**（无空格、无括注），表内名称列的括注/空格仅为可读性。

## 状态列翻转与六件核验记录（2026-12-17 · stage 9 deep-dive 收尾）

**翻转规则**：逐行核文件 —— 先确认 `flows/{磁盘目录名}/` 存在，再逐个点数六件套文件；**六件齐**才把该行 `待深挖` 翻为 `已深挖`，任一缺件则该行必须保持 `待深挖` 并输出缺口清单。

**核验手段（机械，非目视）**：`glob repos/Langgraph/flows/**/*.md` 命中 **72 篇**；`grep "type: flow"` 在 72 个文件各命中 **1** 次（frontmatter `type: flow` 齐备）；逐目录计数 12 目录均为 6 篇。

**翻转结果**：`已深挖` **12 条** / `待深挖` **0 条**；**缺口清单＝空**（无缺件流程）。

| 分析顺序 | 磁盘目录 | 调用树 | 主干流程 | 分支主题 | 跨边界数据流 | 数据结构 | 自查报告 | 六件核验 | 状态列（翻转后） |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 服务进程启动与双图装配 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 2 | 主控状态图4+1拓扑与非流式单轮问答 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 3 | SSE流式问答与事件泵 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 4 | 图级洋葱中间件管线 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 5 | 意图识别节点链路 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 6 | 路由决策节点链路 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 7 | 失败自愈与恢复重放回路 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 8 | 宏观规划与 DAG 并发编排执行 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 9 | 检查点断点恢复与续跑 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 10 | 预算两层解析与运行期收紧 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 11 | 池化通用子代理执行链 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |
| 12 | 运行期数据治理与遥测 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | 6/6 齐 | 已深挖 |

**名称对账（表内名 vs 磁盘目录名）**：序 2（表内 `主控状态图 4+1 拓扑与非流式单轮问答`、磁盘 `主控状态图4+1拓扑与非流式单轮问答`）、序 3（表内 `SSE 流式问答与事件泵`、磁盘 `SSE流式问答与事件泵`）为**表内带空格、磁盘无空格**；序 12 表内带 `（GC / L3 画像折叠 / 观测巡检）` 括注，磁盘目录为 `运行期数据治理与遥测`；序 4 表内带 `（入口段 / 执行段）` 括注，磁盘目录为 `图级洋葱中间件管线`。本轮翻转**以磁盘目录名为准建链，未重命名任何目录**（避免打断 `flows/`、`usecases/`、`global/domains/` 中已落盘的反向链），差异在此登记，供 backlinks / 终检阶段统一裁决。

**已知遗留（不影响本步闸门）**：① 各流程页 `自查报告.md` 中登记的 partial / medium 置信项与低置信取证缺口（序 2、序 3、序 7、序 4 均已自标）需在 coverage 页汇总；② 12 条流程中批 2/3/4 的 54 篇缺 Tier2/3 frontmatter（`domain` / `entry-point` / `related-flows` / `related-contracts` / `related-submodules`），非 Tier1 硬门禁，交 backlinks 阶段按正文已有互链回填，`domain` 不得臆造；③ 目录名含空格差异（序 8 `宏观规划与 DAG 并发编排执行`）需在终检阶段对全库引用做一致性复核。
