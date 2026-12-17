---
title: Langgraph Agent 运行时系统架构
type: system-architecture
created: 2026-12-17
updated: 2026-12-17
repo: global
sources: []
confidence: high
status: active
---

# Langgraph Agent 运行时系统架构

> **解决什么问题**：把 LLM 能力做成**可控、可治理、可续跑**的后端服务 —— 一次对话回合要能认意图、选路由、走横切中间件、落检查点；长程任务要能拆 DAG、并发派发、滚动接力、断点续跑；运行期还要能被预算卡掐住、被三层记忆喂饱、被遥测与反思观测。
> **由什么拼成**：单仓 Langgraph，8 个 submodule 沿 9~10 层单向分层排布 —— 接入层（`api/`、`main.py`）→ 组合根（`app/`、`app/assembly/`）→ 图编排内核（`graphs/`）→ 中间件管线（`graphs/middlewares/`）→ 领域组件（`components/`）→ 契约层（`protocols/`、`schemas/`）→ 配置与预算（`config/`、`infra/budget/`）→ 基础设施适配（`infra/llm`、`tools`、`mcp`、`vector`、`deep_agent`、`eventbus`）→ 运行期治理（`infra/checkpoint`、`maintenance`、`observability`、`cybernetics`）。
> **最关键的跨边界协作**：进出面是 HTTP/JSON 与 HTTP+SSE（外加一条 `interrupt()` 人工审批挂起通道）；外呼面是 LLM 推理与 MCP 工具调用；同仓内闭合的两条契约是**检查点持久化**（装配/图执行写 ↔ 规划 dispatcher 断点恢复读）与**任务验证成功事件**（规划 dispatcher 发 ↔ 反思订阅者收，进程内 asyncio pub/sub）。
>
> **本页视角**：`index.md` 答「库里有哪些知识」（编目），本页答「架构上这些部件如何组合」（装配与依赖）。业务域名词见 `global/domains/*`，逐步执行细节见 `repos/Langgraph/flows/*/主干流程`。

## 系统架构图

下图为该系统**自身**的顶层架构（本库为单仓，不画跨仓图）。subgraph 即分层边界，边标注调用/数据方向；虚线为「契约依赖（DIP）」与「事件流」。

```mermaid
flowchart TD
    CLIENT["外部调用方 / 流式客户端 / 人工审批端"]

    subgraph S1["接入层 · api/ + main.py"]
        MAIN["main.py:start_server()"]
        API["api/server.py: /health · /v1/agent/chat · /v1/agent/chat/stream"]
        OPS["api/ops_router.py: /v1/ops/observability/{inspect,report}"]
    end

    subgraph S2["组合根 · app/ + app/assembly/"]
        APP["AgentApplication.from_config_files()"]
        CONT["Container 五阶段 DI 装配 01_core_infra→05_planning_pipe"]
        ASSEMBLE["assemble_dual_graphs() + _build_graph_middlewares()"]
    end

    subgraph S3["图编排内核 · graphs/"]
        MG["master_graph: 封版 4+1 拓扑 intent→routing→execution→END + recovery"]
        SG["streaming_graph: SSE 流式拓扑"]
        STATE["MasterAgentState 15 键共享状态"]
    end

    subgraph S4["中间件管线 · graphs/middlewares/"]
        MW["ContextGuard → MemoryCommit → RouteApproval → KnowledgeRag（编译期逆序包裹）"]
    end

    subgraph S5["领域能力组件 · components/"]
        DOM["intent 意图识别 · routing 路由决策 · planning DAG 编排与接力"]
        DOM2["recovery 失败自愈 · internal_knowledge 内部知识 · reflection 反思与预算卡采矿"]
    end

    subgraph S6["契约层 · protocols/ + schemas/ <br/>（唯一叶节点 / DIP 契约源）"]
        PR["protocols 22 导出符号"]
        SC["schemas 30 导出符号"]
    end

    subgraph S7["配置与预算治理 · config/ + infra/budget/"]
        CFG["JSON 配置 + 环境变量覆盖 + 启动校验"]
        BUD["预算卡四元组 相位1 粗键 → 相位2 细键，四级回退 level_0→level_3"]
    end

    subgraph S8["基础设施适配 · infra/llm · tools · mcp · vector · deep_agent · eventbus"]
        LLM["llm provider 适配 + llm_factory"]
        MCP["mcp 客户端管理器 + 工具提供者"]
        POOL["deep_agent 子代理池 Semaphore 8"]
        BUS["eventbus 进程内 asyncio pub/sub"]
    end

    subgraph S9["运行期治理与持久化 · infra/checkpoint · maintenance · observability · cybernetics"]
        CK["checkpoint: dag_checkpoint:step_N + DeferredCheckpointSaver"]
        GCS["maintenance: SessionGC 归档 + 事实按日折叠"]
        OBS["observability: 结构化日志 / 指标看板"]
        CYB["cybernetics: 过程→事件固化印记"]
    end

    EXT1["外部 LLM 供应商"]
    EXT2["外部 MCP 服务端"]
    EXT3["宿主机文件系统 / 本地 embedding"]

    CLIENT -->|"HTTP/JSON 同步问答"| API
    API -->|"SSE 事件帧 status/step/token/approval_required/done/error"| CLIENT
    MW -.->|"interrupt() 挂起 + approval_required"| CLIENT
    MAIN -->|"uvicorn.run"| API
    API -->|"create_app() 时构造"| APP
    OPS -->|"巡检 / 报告"| OBS
    APP --> CONT
    CONT --> ASSEMBLE
    ASSEMBLE -->|"编译双图"| MG
    ASSEMBLE -->|"编译双图"| SG
    ASSEMBLE -->|"组装 4 个无状态中间件"| MW
    MG -->|"挂载 entry_mws / exec_mws"| MW
    MG <-->|"互为双向 depends-on（唯一耦合对）"| MW
    MG --> STATE
    MW --> STATE
    MG -->|"节点调用"| DOM
    MW -->|"管线调用"| DOM2
    DOM -->|"Kahn 校验 DAG / 派发"| POOL
    DOM -->|"读断点恢复状态"| CK
    MG -->|"单步 offload_and_seal 后落检查点"| CK
    DOM -->|"发 TaskVerifiedSuccessEvent"| BUS
    BUS -.->|"事件订阅"| DOM2
    DOM -->|"相位2 细键重算并发/接力/重规划"| BUD
    MG -->|"运行期取卡"| BUD
    CFG --> BUD
    LLM -->|"HTTPS 外呼 timeout 15s / retries 0..5"| EXT1
    MCP -->|"MCP JSON-RPC 风格调用"| EXT2
    LLM --> EXT3
    POOL -->|"产物落盘"| EXT3
    GCS --> EXT3
    OBS -.->|"遥测三腿：日志 + 事件 + 反思产物"| BUS
    CYB -.->|"过程固化印记"| OBS
    DOM -.->|"实现注入（DIP）"| PR
    DOM2 -.->|"实现注入（DIP）"| PR
    MW -.->|"GraphMiddlewareProtocol"| PR
    MG -.->|"MasterAgentState / PipelineEnvelope"| SC
    CFG -.->|"catalog 模型"| SC
```

**读图要点（三条结构事实）**

1. **唯一组合根**：只有 `app/`（`container.py` + `assembly/`）被允许「知道全部」；它同时编译双图、组装中间件、装配 9 层依赖。其余所有层之间的实现耦合一律经 `protocols/` 注入（依赖倒置，见 [[repos/Langgraph/submodules/契约与协议层/overview]]）。
2. **唯一双向耦合对**：`graphs/` 与 `graphs/middlewares/` 互为 `depends-on` —— 中间件是图节点的横切包装，图又是中间件的宿主，二者必须成对演进。其余 submodule 依赖均为单向（见下节依赖表）。
3. **唯一叶节点**：契约层（`protocols/` + `schemas/`）`depends-on: []`。它向下不依赖任何一层，是全仓的地基；`MasterAgentState`、`PipelineEnvelope/ResolveProblem`、`GraphMiddlewareProtocol`、`BudgetCard`、`StepExecutionRecord`、`TaskVerifiedSuccessEvent` 是跨域共享的六个契约面。

## 子系统与仓库职责

**仓级（1 个已 ingest 仓）**

- **Langgraph（Agent 运行时服务）** → 承接 HTTP/SSE 对话入口，用一张封版 4+1 主控状态图 + 洋葱中间件跑完单轮与流式回合，用 DAG 规划编排与滚动接力跑完长程任务，并由预算卡、三层记忆、检查点、会话回收与遥测兜住治理面 → [[repos/Langgraph/overview]]
  - 技术栈与分层细节见 [[repos/Langgraph/architecture]]；对外接口与外部依赖见 [[repos/Langgraph/api-surface]]、[[repos/Langgraph/api-depend]]。

**子系统（8 个 submodule，按依赖顺序由下至上）**

| # | 子系统 | 一句话职责 | 边界（不做什么） | 依赖 |
|---|---|---|---|---|
| 1 | 契约与协议层 | 用 `Protocol` + 不可变 Pydantic 模型定义全仓依赖倒置的契约源与数据形状 | 不含任何实现与状态，是唯一叶节点 | `[]` |
| 2 | 配置与预算治理 | JSON 配置加载 + 环境变量覆盖 + 启动校验，并把预算卡解析为四元组（双相位、四级回退） | 只定值与解析，不含「怎么用这轮预算」 | 契约与协议层 |
| 3 | 基础设施适配层 | LLM 网关、工具、MCP 客户端、向量库、文件系统沙箱、事件总线、子代理池等外部能力适配 | 不承载业务编排逻辑，只做能力封装与重试/超时 | 契约与协议层（正文指向） |
| 4 | 运行时治理与持久化 | 检查点落盘与延迟绑定、会话 GC 归档、遥测与观测看板、控制论固化印记 | 不参与主链决策，与主控状态图域正交 | 契约与协议层、配置与预算治理、基础设施适配层 |
| 5 | 领域能力组件 | 意图识别、路由决策、DAG 规划与接力、失败自愈、内部知识引擎、反思与预算卡采矿 | 不自己定义图拓扑（由内核挂载），不自己定预算上限 | 契约与协议层、基础设施适配层、配置与预算治理、运行时治理与持久化 |
| 6 | 图编排内核 | 封版 4+1 主控状态图、15 键共享状态、条件边决策与自愈熔断，编译出同步/流式双图 | 不实现具体业务能力，只负责「挂」与「路由」 | 契约与协议层、图中间件管线、运行时治理与持久化 |
| 7 | 图中间件管线 | 洋葱 AOP：4 个无状态中间件（`ContextGuard`、`MemoryCommit`、`RouteApproval`、`KnowledgeRag`）按编译期逆序包裹节点 | 不决定图拓扑，不持有跨请求可变状态 | 图编排内核、契约与协议层、领域能力组件、运行时治理与持久化 |
| 8 | 装配与接入网关 | **唯一组合根**：FastAPI 路由与 CORS/trace 中间件 + 五阶段 DI 装配 + 双图编译 + 中间件组装 | 不做业务判断，只做「接线」与入站清洗 | （无显式 depends-on，允许知道全部） |

逐子系统链接（每域六件套：overview / api-both / feature-coupling / constrains / data-models / state-transition）：

- [[repos/Langgraph/submodules/装配与接入网关/overview]] · [[repos/Langgraph/submodules/图编排内核/overview]] · [[repos/Langgraph/submodules/图中间件管线/overview]] · [[repos/Langgraph/submodules/领域能力组件/overview]]
- [[repos/Langgraph/submodules/契约与协议层/overview]] · [[repos/Langgraph/submodules/配置与预算治理/overview]] · [[repos/Langgraph/submodules/基础设施适配层/overview]] · [[repos/Langgraph/submodules/运行时治理与持久化/overview]]

**业务域视角（8 域，与子系统正交的名词切面）**

主控状态图域是骨架母域 → 会话回合域包在其外（进出面）→ 意图与路由域、失败自愈域、规划编排域挂在骨架上 → 预算治理域、记忆与知识域作为被所有域取用的资源约束面 → 运行期治理域正交收口。逐域见 [[global/domains/主控状态图域]]、[[global/domains/会话回合域]]、[[global/domains/意图与路由域]]、[[global/domains/失败自愈域]]、[[global/domains/规划编排域]]、[[global/domains/预算治理域]]、[[global/domains/记忆与知识域]]、[[global/domains/运行期治理域]]。

## 跨仓交互与契约

**当前为单仓，无跨仓契约**（`global/contracts/*` 7 篇的 `consumer-repo` / `provider-repo` 两端同属 Langgraph，或对端仓尚未 ingest）。但系统存在明确的**跨边界交互**，按 status 分两类：

**A. 同仓两端、已闭合（status: active）**

| 契约 | 边界种类 | 两端 | 破坏性约束 |
|---|---|---|---|
| [[global/contracts/检查点持久化契约]] | 本地结构落盘（`contract-kind: frame`） | 装配/图执行**写** ↔ 规划 dispatcher 断点恢复**读** | 改 `thread_id` 语义即破坏断点恢复与滚动接力 |
| [[global/contracts/任务验证成功事件契约]] | 进程内 asyncio pub/sub | 规划 dispatcher **发** ↔ 反思订阅者**收** | 字段以 `schemas/planning_events.py` 为唯一权威 |

**B. 只有一端、对端待接合（status: partial）**

| 契约 | 边界种类 | 本仓一端 | 缺失的另一端 |
|---|---|---|---|
| [[global/contracts/HTTP回合问答接口契约]] | HTTP/JSON 同步，`POST /v1/agent/chat` | 装配与接入网关 | 外部调用方（未 ingest）。`ChatTurnResponse` 为 `extra=forbid`（改名即破坏），请求侧 `extra=ignore`（静默丢弃） |
| [[global/contracts/SSE流式事件契约]] | HTTP+SSE，`POST /v1/agent/chat/stream` | 装配与接入网关 + 图中间件管线 | 流式客户端（未 ingest）。已取证事件名闭集 `status/step/token/approval_required/done/error`，`data` 为字典，`token` 带 `content` |
| [[global/contracts/人工审批挂起恢复契约]] | `interrupt()` 挂起 + SSE `approval_required` 双通道 | 图中间件管线（`route_approval`） | 人工审批端（未 ingest）。**挂起侧有证据、回执侧无证据** |
| [[global/contracts/LLM模型调用契约]] | HTTPS 外呼 | 基础设施适配层（`llm_factory`） | LLM 供应商（外部服务）。已取证 `timeout 15.0s`、`max_retries 0..5`、`bypass_proxy`；凭据 env 仅补空不覆盖 |
| [[global/contracts/MCP工具调用契约]] | MCP（JSON-RPC 风格），`langchain-mcp-adapters` | 基础设施适配层（`infra/mcp`） | 外部 MCP 服务端（未 ingest）。工具入出参 schema 未取证 |

**C. 双向都缺的边（本仓侧亦无契约页，优先级最低）**

- `GET /health` 探活与 `POST/GET /v1/ops/observability/{inspect,report}` 运维观测 —— 对端（探针 / 运维看板）未 ingest，**且本仓响应体字段与 handler 名未取证**，登记在 [[repos/Langgraph/api-surface]] 与 [[global/architecture/coverage]] 的待接合表。
- Qdrant 向量检索 —— [[repos/Langgraph/api-depend]] 明确标注「无独立契约页」；失败影响是知识召回为空、`rag_context` 缺失，回答退化为纯通用对话（不阻断主链路）。

**D. 不计为跨仓边的宿主机依赖**：`node`/`git` 可执行文件、本地文件系统（L3 画像 `./data/user_memory`、GC 归档 `./data/gc_archive/sessions.jsonl`）、本地 embedding（`sentence-transformers` + `tiktoken`）—— 另一端是宿主环境而非仓库，登记在 [[repos/Langgraph/api-depend]]。

## 关键端到端流程

按业务价值择要 6 条（全量 12 条流程清单见 [[repos/Langgraph/candidate-flow]]，12/12 已深挖）：

1. **服务启动与对话入口就绪** —— `main.py:start_server()` 读配置 → `uvicorn.run("api.server:app")` → import 时 `create_app()` → `AgentApplication.from_config_files()` 完成配置加载 + 五阶段容器装配 + 双图编译 → `lifespan()` 接管启动/关闭与遥测三腿。→ [[global/use-cases/服务启动与对话入口就绪]] · [[repos/Langgraph/flows/服务进程启动与双图装配/主干流程]]
2. **单轮对话问答端到端** —— `POST /v1/agent/chat` → 门面 `_aprepare_turn()` 构造 15 键初始状态（含 L3 折叠与 `RemoveMessage` 裁剪）→ 主干成 `intent_recognition_node`（七步、唯一带 `user_profile` 的构造点）→ `routing_node`（四分支裁决）→ `execution` → `END` → 单步 `offload_and_seal` 后立刻 `save_checkpoint`。→ [[global/use-cases/单轮对话问答端到端]] · [[repos/Langgraph/flows/意图识别节点链路/主干流程]] · [[repos/Langgraph/flows/路由决策节点链路/主干流程]] · [[repos/Langgraph/flows/图级洋葱中间件管线/主干流程]]
3. **流式问答与人工审批挂起** —— 端点只做「总超时包裹 + `StreamEvent` 逐帧写 SSE」，实现是「图泵 + 进度泵 + 合并队列 + 单消费循环」；高危操作在中间件内经 `interrupt()` 挂起，客户端收到 `approval_required` 后回执恢复续跑（回执侧无证据，见契约）。→ [[global/use-cases/流式对话问答与人工审批挂起]] · [[repos/Langgraph/flows/SSE流式问答与事件泵/主干流程]] · [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程]]
4. **长程复杂任务编排与滚动接力** —— 问答判定 `task_type=complex_plan` 后进入：相位 1 粗键收紧 planner 探测轮次 → LLM 产 `ExecutionPlan`（Kahn 算法强制校验 DAG）→ 相位 2 细键重算并发/接力/重规划上限并热更新 → `DeepAgentPool` 借 runner（`Semaphore(8)`）派发 → 单棒耗尽自动接棒、断点续跑不重跑。→ [[global/use-cases/长程复杂任务编排与滚动接力]] · [[repos/Langgraph/flows/宏观规划与 DAG 并发编排执行/主干流程]] · [[repos/Langgraph/flows/预算两层解析与运行期收紧/主干流程]] · [[repos/Langgraph/flows/池化通用子代理执行链/主干流程]] · [[repos/Langgraph/flows/检查点断点恢复与续跑/主干流程]]
5. **失败自愈与断点续跑** —— 异常标准化为 `FailureContext` → 条件边导至 `recovery_node` → 自愈责任链产 `RecoveryOutcome` → `_route_after_recovery` 决定重放阶段（能就近回填不从头）或熔断终局；进程重启则由检查点读侧 `_restore_state()` 恢复。→ [[global/use-cases/失败自愈与断点续跑]] · [[repos/Langgraph/flows/失败自愈与恢复重放回路/主干流程]]
6. **记忆召回与画像沉淀 + 运行期回收巡检** —— 回合前 `KnowledgeRag` 把会话级记忆与 L3 折叠塞进 `rag_context`，回合后 `MemoryCommit` 落会话工作记忆；任务成功事件驱动反思产出。正交侧 `lifespan()` 拉起治理任务：`SessionGC` 归档（而非删除）、用户事实按日折叠、遥测与熵指标经 `/v1/ops/observability/{inspect,report}` 巡检。→ [[global/use-cases/记忆召回与用户画像沉淀]] · [[global/use-cases/运行期会话回收与观测巡检]] · [[repos/Langgraph/flows/运行期数据治理与遥测/主干流程]]

## 演进与盲区

- 覆盖度、挖掘深度（当前 `流程已深挖`）、待接合边清单与 low-confidence 盲区，**一律以 [[global/architecture/coverage]] 为权威记录**；本页只做架构组合叙事，不承担完整性职责。
- 架构层需保留的三个口子（切勿据此下强结论）：① **外部对端整体缺失** —— 5 条跨边界契约与 2 条「双向都缺」的边，证据只到本仓出口；② **未取证实现体** —— `infra/checkpoint/deferred.py`、`infra/maintenance/session_gc.py`、`infra/observability/core.py`、`components/planning/dispatcher.py:120-201`、`components/internal_knowledge/**`、`components/intent/**`、`components/recovery/**` 仅到门面级；③ **高危缺陷线索** —— `app/container.py::_build_graph_middlewares` 仅 4 形参却传入 `memory_recall_top_k=`，按现源码将抛 `TypeError`（推断未运行验证），另 `schemas/__init__.py`、`protocols/__init__.py` 的 `__all__` 含未 import 符号使 `import *` 失败，两条均汇总于 [[repos/Langgraph/constraints]]。
- 结构性演进方向（由架构咬合推出，非路线图承诺）：契约层是唯一叶节点，任何跨层新增能力优先在 `protocols/`+`schemas/` 落契约；中间件与图内核是唯一双向耦合对，二者改动须成对评审；组合根是唯一接线点，新增子系统只应在此处被装配。
