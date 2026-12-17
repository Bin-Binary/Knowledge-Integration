---
title: 图编排内核
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/submodules/契约与协议层
  - Langgraph/submodules/图中间件管线
  - Langgraph/submodules/运行时治理与持久化
---

# Langgraph / 图编排内核 子模块概览

> 图编排内核是 Langgraph 仓的**封版 4+1 主控状态图**：`intent_recognition → routing → execution → END` 四个业务节点加 `recovery_node` 自愈闭环。
> 它只做三件事——**固定拓扑**、**条件边判据**、**状态契约**；所有横切关注点外包给 `graphs/middlewares/`，所有实际任务外包给 `protocols/` 注入的执行器。
> 拓扑封版后不再增删节点，新增能力只能落在「节点工厂 / 中间件 / 执行器」三处。

## 模块定义

图编排内核负责实现 Langgraph 仓中的**「单轮会话的图级编排与流转裁决」**：以 `graphs/master_graph.py:build_master_agent_graph()` 把四个节点工厂与四条条件边编译成 `CompiledStateGraph`，以 `graphs/state.py:MasterAgentState` 作为全图唯一状态契约，由 `_route_after_intent/_route_after_routing/_route_after_execution/_route_after_recovery` 依据状态字段裁决下一跳，由 `graphs/recovery_graph.py:create_recovery_node()` 承担失败自愈与熔断收口。

## 子模块上下文

所属仓与兄弟子模块见 [[repos/Langgraph/overview]]（仓级「模块职责与组织」图中 `KERNEL` 节点即本子模块）。

```mermaid
graph TD
    Parent["Langgraph 仓"] --> Self["本子模块：图编排内核"]
    Self -->|use 契约 Protocol| CONTRACTS["兄弟子模块：契约与协议层"]
    Self -->|挂载洋葱管线 compose_middlewares| MW["兄弟子模块：图中间件管线"]
    Self -->|@log_execution 切面| RT["兄弟子模块：运行时治理与持久化"]
    GW["兄弟子模块：装配与接入网关"] -->|唯一装配方 build_master_agent_graph| Self
    DOMAIN["兄弟子模块：领域能力组件"] -.->|按 target_node 被分派| Self
```

- [[repos/Langgraph/submodules/契约与协议层/overview]]：节点工厂只依赖 `protocols/` 的 `IntentRecognizerProtocol` / `RouterProtocol` / `RecoveryManagerProtocol` / `AgentResolverProtocol` 与 `schemas/` 的 `AgentResponse` 等，不 import 任何具体实现。
- [[repos/Langgraph/submodules/图中间件管线/overview]]：本子模块把 `entry_middlewares` 挂到 intent 节点、`execution_middlewares` 挂到 execution 节点，挂载点为 `compose_middlewares`；中间件返回的增量字典与本子模块的 state 合并。
- [[repos/Langgraph/submodules/运行时治理与持久化/overview]]：节点编译与执行日志经 `infra.log_execution`；`checkpointer` 由调用方注入，决定断点恢复能力。
- [[repos/Langgraph/submodules/装配与接入网关/overview]]：全仓唯一调用 `build_master_agent_graph()` 的地方（`app/container.py` 的 `assemble_master_graph` / `assemble_dual_graphs`），依赖经 `ctx.services["base_graph_deps"]` 注入。

## 模块职责与组织

```mermaid
graph TD
    MFG["主图编译单元 master_graph：4+1 拓扑封版 + 双执行节点工厂选型 + 中间件挂载 + 四条条件边"] --> NF["节点工厂单元 intent/routing/execution/recovery_graph：RouteContext 组包 + 异常翻译 + 状态回填"]
    MFG --> GU["条件边判据单元 guards：四个 _route_after_* 谓词 + 默认熔断上限常量"]
    MFG --> SC["阶段编译单元 utils/stage_compiler：阶段化编译辅助"]
    NF --> ST["状态契约单元 state：MasterAgentState + extract_domain_context_from_state"]
    GU --> ST
    SC --> MFG
```

| 单元 | 源码 | 承担的职责 |
|---|---|---|
| 主图编译单元 | `graphs/master_graph.py` | 声明节点名常量（`INTENT_NODE="intent_recognition"`、`ROUTING_NODE="routing"`、`EXECUTION_NODE=TargetDomain.EXECUTION.value`、`RECOVERY_NODE="recovery_node"`）；装配节点与四条条件边；按 `enable_streaming` 二选一执行节点工厂；挂载 entry/execution 中间件 |
| 节点工厂单元 | `graphs/{intent,routing,execution,recovery}_graph.py` | 入参解包 → 组 `RouteContext` → 调用领域协议 → 异常交 `map_exception` 翻译为 `failure_context` → 成功时显式清 `failure_context`/`recovery_outcome` |
| 条件边判据单元 | `graphs/guards.py`（判据逻辑在主图编译期装配） | 四个路由谓词、`_route_after_recovery` 的 `_last_failed_node` 前缀归一化、`DEFAULT_MAX_RECOVERY_ATTEMPTS` |
| 状态契约单元 | `graphs/state.py` | `MasterAgentState` TypedDict、`extract_domain_context_from_state()` |
| 阶段编译单元 | `graphs/utils/stage_compiler.py` | 阶段化编译辅助（由 `graphs/` 根下下沉至此，见仓级架构演进记录；本轮未逐行取证，职责定位**置信度:中**） |

## 名词解释

术语全文见 [[repos/Langgraph/glossary]]，此处只列本子模块特有者。

- **4+1 主控状态图**：永久四业务节点（intent/routing/execution/self 之外的 recovery）加自愈闭环的封版拓扑。
- **条件边判据**：`_route_after_intent/_routing/_execution/_recovery` 四个纯状态谓词，出口判据全部是 state 字段（`failure_context is not None` → 自愈；`is_terminal` → END；routing 另需 `route_decision is None` → 自愈）。
- **双执行节点工厂**：`create_execution_node`（非流式）与 `create_streaming_execution_node`（流式，经 `get_stream_writer()` 分发 token/step/final_response），由 `enable_streaming` 编译期二选一。
- **熔断计数**：`_recovery_attempts` 由 `create_recovery_node` 维护，配合 `wrap_recovery_node(max_attempts=...)` 决定何时放弃自愈。
- **前缀归一化**：`_route_after_recovery` 把 `_last_failed_node` 的失败阶段串映射回节点——`agent_execution:` / `middleware:knowledge_rag` / `middleware:route_approval` / `middleware:memory_commit` → EXECUTION；其它 `middleware:*` → INTENT。
- **阶段化状态还原**：`DEFAULT_STAGE_RESTORE_MAP = {"intent_recognition": ("intent_result", IntentResult), "routing": ("route_decision", RouteDecision)}`，自愈成功后按类型匹配回填。

## 职责边界

**负责:**

- 4+1 拓扑的声明性装配与封版（`build_master_agent_graph`）：节点、边、入口点 `START→intent_recognition`。
- 一轮会话的全部流转裁决：失败转自愈、终态转 END、自愈后的推进/重放跳转。
- 状态契约定义与领域上下文抽取口径（`MasterAgentState` / `extract_domain_context_from_state`）。
- 异常到 `failure_context` 的统一翻译边界（经注入的 `map_exception`）。
- 自愈熔断计数与保底话术收口。

**不负责:**

- 上下文裁剪、知识召回、人工审批、记忆提交等横切逻辑（由 [[repos/Langgraph/submodules/图中间件管线/overview]] 负责，置信度:高）。
- 执行的语义实现：对话工具循环、DAG 规划编排、知识引擎读写（由 [[repos/Langgraph/submodules/领域能力组件/overview]] 负责，置信度:高）。
- Protocol / Pydantic 契约的定义与不可变约束（由 [[repos/Langgraph/submodules/契约与协议层/overview]] 负责，置信度:高）。
- 检查点落盘、会话 GC、可观测与控制论固化（由 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 负责，置信度:高）。
- 图何时编译、注入哪份实现、`max_recovery_attempts` 取哪个值（由 [[repos/Langgraph/submodules/装配与接入网关/overview]] 与 [[repos/Langgraph/submodules/配置与预算治理/overview]] 负责，置信度:高）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langgraph`（`StateGraph` / `CompiledStateGraph` / `interrupt`） | 图编译、条件边、superstep 执行与挂起语义 | [[repos/Langgraph/api-depend]] |
| 契约与协议层 | 意图识别、路由、执行器解析、自愈管理的 Protocol 与 schema 入出参 | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| 图中间件管线 | entry/execution 中间件的洋葱挂载与 `GraphInterrupt` 放行 | [[repos/Langgraph/submodules/图中间件管线/overview]] |
| 运行时治理与持久化 | `@log_execution` 执行日志切面、注入式 checkpointer | [[repos/Langgraph/submodules/运行时治理与持久化/overview]] |
| 配置与预算治理 | `budget.defaults.max_recovery_attempts` 等运行期取值 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| 跨边界接口汇总 | 上述 Protocol 的完整签名与依赖清单 | [[repos/Langgraph/api-depend]] |

## 相关流程

- 流程候选总清单：[[repos/Langgraph/candidate-flow]]
- 候选流 2「主控状态图 4+1 拓扑与非流式单轮问答」（`api/server.py:chat_turn_endpoint()` 驱动）
- 候选流 3「SSE 流式问答与事件泵」（`enable_streaming=True` 编译的流式图）
- 候选流 5 / 6 / 7「意图识别节点链路」「路由决策节点链路」「失败自愈与恢复重放回路」（对应本子模块三个节点工厂）

> 上述流程的深挖页（调用树/主干流程/分支主题/跨边界数据流/数据结构/自查报告）在 deep-dive 阶段落盘后回填此处链接。

配套成员页：[[repos/Langgraph/submodules/图编排内核/api-both]]、[[repos/Langgraph/submodules/图编排内核/feature-coupling]]、[[repos/Langgraph/submodules/图编排内核/state-transition]]、[[repos/Langgraph/submodules/图编排内核/constrains]]、[[repos/Langgraph/submodules/图编排内核/data-models]]。
