---
title: Langgraph 仓库概览
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/submodules/图编排内核
  - Langgraph/submodules/图中间件管线
  - Langgraph/submodules/契约与协议层
  - Langgraph/submodules/配置与预算治理
  - Langgraph/submodules/装配与接入网关
  - Langgraph/submodules/基础设施适配层
  - Langgraph/submodules/运行时治理与持久化
  - Langgraph/submodules/领域能力组件
---

# Langgraph 概览

> 本仓**不是 LangGraph 框架源码**，而是以 LangGraph `StateGraph` 为骨架的**生产级 Agent 运行时**（Python 3.10+ / FastAPI）。
> 核心形态是**4+1 极简主控状态图**（intent → routing → execution → END，外加 recovery 自愈闭环），所有横切关注点收口为 `graphs/middlewares/` 的**洋葱中间件管线**。
> 所有外部能力（LLM 网关、工具、MCP、Skill、向量库、检查点、知识库）都通过 `protocols/` 的 Protocol 契约按依赖倒置注入，装配动作集中在唯一的组合根 `app/container.py`。

## 模块定义

Langgraph 仓负责实现**「多轮 Agent 会话的图编排、横切治理与外部能力装配」**：以封版的 4+1 主控状态图驱动一轮会话（意图识别 → 路由决策 → 多态执行 → 自愈闭环），在图级洋葱中间件上挂载上下文守卫、知识召回、人工审批与记忆提交，由多态执行器池完成实际任务；配置治理、预算解析、检查点持久化、可观测与控制论固化等运行时能力由 `infra/**` 提供，统一经 `protocols/` 契约向外暴露，`components/**` 承载各领域能力组件。

## 模块职责与组织

```mermaid
graph TD
    GW["装配与接入网关: 五阶段 DI 装配 + HTTP/SSE 接入 + 会话轮次驱动"] --> KERNEL["图编排内核: 4+1 主控状态图 + 条件边决策 + 自愈熔断"]
    GW --> MW["图中间件管线: 洋葱 AOP, 挂载横切关注点"]
    GW --> CFG["配置与预算治理: 配置加载归一化 + 两层预算卡片解析"]
    GW --> DOMAIN["领域能力组件: 多态执行器池 + DAG 规划 + 意图/路由/自愈/复盘"]
    GW --> INFRA["基础设施适配层: LLM 网关/工具/MCP/Skill/向量库/沙箱"]
    GW --> RT["运行时治理与持久化: 检查点/会话 GC/可观测/控制论固化"]
    MW --> KERNEL
    MW --> CONTRACTS["契约与协议层: protocols 14 + schemas 10, 依赖倒置唯一契约源"]
    KERNEL --> CONTRACTS
    KERNEL --> RT
    CFG --> CONTRACTS
    INFRA --> CONTRACTS
    RT --> CONTRACTS
    DOMAIN --> CONTRACTS
    DOMAIN --> INFRA
    DOMAIN --> RT
```

各子模块的职责边界与内部细节见子模块设计页：

- [[repos/Langgraph/submodules/图编排内核/overview]]：`graphs/master_graph.py`、`graphs/state.py`、intent/routing/execution/recovery 四图、`guards.py`、`utils/stage_compiler.py`
- [[repos/Langgraph/submodules/图中间件管线/overview]]：`graphs/middlewares/` 洋葱管线（context_guard、knowledge_rag、route_approval、memory_commit）
- [[repos/Langgraph/submodules/契约与协议层/overview]]：`protocols/*.py` 与 `schemas/*.py`（叶节点，纯 pydantic / Protocol）
- [[repos/Langgraph/submodules/配置与预算治理/overview]]：`config/**` 与 `infra/budget/**`
- [[repos/Langgraph/submodules/装配与接入网关/overview]]：`main.py`、`bootstrap.py`、`app/**`、`api/**`
- [[repos/Langgraph/submodules/基础设施适配层/overview]]：`infra/llm`、`infra/backends`、`infra/tools`、`infra/mcp`、`infra/skills`、`infra/vector`、`infra/deepagent`、`infra/event_bus`
- [[repos/Langgraph/submodules/运行时治理与持久化/overview]]：`infra/checkpoint`、`infra/maintenance`、`infra/observability`、`infra/cybernetics`
- [[repos/Langgraph/submodules/领域能力组件/overview]]：`components/agents`、`components/planning`、`components/intent`、`components/routing`、`components/recovery`、`components/reflection`、`components/incident_triage`、`components/internal_knowledge`

## 名词解释

本节只收录本仓特有的核心术语，通用编程术语不列；完整术语表见 [[repos/Langgraph/glossary]]。

- **4+1 主控状态图**：`graphs/master_graph.py` 定义的封版拓扑，四个业务节点 intent/routing/execution 加一个 recovery 自愈节点，条件边 `_route_after_intent/_routing/_execution/_recovery` 决定流转。
- **洋葱中间件**：`GraphMiddlewareProtocol`（`middleware_id` + `__call__(state, next_fn)`）实现的 AOP 管线，由 `compose_middlewares` 统一异常边界并显式放行 `GraphInterrupt`，横切关注点不进主图节点。
- **多态执行器（AgentProtocol）**：`execution` 节点按路由决策分派的执行体，含对话型（GeneralChatAgent，多轮 MCP/Skill 工具循环）、知识型（plannable=False，纯领域 ACL）、垂直渲染型与规划求解型（跨领域 DAG 编排）。
- **MasterAgentState**：全图唯一状态契约（`graphs/state.py`），配套 `extract_domain_context_from_state` 供中间件与组件抽取领域上下文。
- **两层预算卡片**：预算策略按「粗键（complex_plan，planner 相位）/细键（执行器签名）」两级解析，`infra/budget` 提供 policy_seed 与 wiki_card 两类来源并支持回退。
- **L3 用户记忆**：跨会话长期偏好，按 `(tenant_id, user_id)` 落 `data/user_memory/**`，经 `profile_view` 折叠后在 `_prepare_turn` 中注入 `user_profile["l3_facts"]`。
- **控制论固化**：`infra/cybernetics` 的 process→event 维度剪切（`culminate_process` / `reinject_baseline`），把过程噪声剥离为可继承的静态印记。
- **同构知识引擎**：`components/internal_knowledge/**` 的采集—整理—存储—召回闭环，知识读写分离，深学习插件 `plannable=False` 与执行链隔离。

## 模块上下文

```mermaid
graph TD
    subgraph Langgraph_Group [Langgraph Group]
        Langgraph["Langgraph Agent 运行时"]
    end
    subgraph Callers [Callers]
        BizApp["业务调用方: HTTP/SSE 会话请求"]
        OpsConsumer["运维消费方: 可观测 inspect/report 拉取"]
    end
    subgraph DMs [外部依赖系统]
        LLMGw["LLM 网关: OpenAI 兼容模型服务"]
        VecDB["向量库: Qdrant"]
        CkptDB["检查点存储: SQLite agent_threads.sqlite"]
        MCPSrv["MCP 服务端: 外部工具协议服务"]
        SkillDoc["Skill 文档目录与文件系统沙箱"]
    end
    BizApp -->|use| Langgraph
    OpsConsumer -->|use| Langgraph
    Langgraph -->|use| LLMGw
    Langgraph -->|use| VecDB
    Langgraph -->|use| CkptDB
    Langgraph -->|use| MCPSrv
    Langgraph -->|use| SkillDoc
    classDef myStyle fill:#f9f,stroke:#333,stroke-width:2px,stroke-dasharray: 5 5;
    class Langgraph myStyle;
```

**依赖的外部接口:**

- **LLM 网关**：经 `ToolCallingLLMProtocol` 全链透传调用，`infra/llm` 洋葱切面提供 backup_failover、gateway_400_retry、output_healers、chunked_structured 等 8 类韧性策略。
- **向量库（Qdrant）**：经 `VectorStoreProtocol` 做知识召回与写入，`internal_knowledge` 侧读写分离（执行前只读召回 / 独立深学习）。
- **检查点存储（SQLite）**：经 `PersistenceProtocol` 与 `DeferredCheckpointSaver` 落 `data/checkpoints/agent_threads.sqlite`，`session_id` 直接作为 `thread_id` 支撑断点恢复。
- **MCP 服务端**：经 `infra/mcp` 接入，单服务超时或异常只记日志跳过，不拖垮启动生命周期；`McpServerConfig` 局部 `extra="ignore"` 兼容第三方非标字段。
- **Skill 文档与文件系统沙箱**：经 `infra/backends`（filesystem/sandbox/permissions/verification）访问，落盘类动作受权限与校验中间层约束。
- 对外提供的接口详见 [[repos/Langgraph/api-surface]]。

## 职责边界

**负责:**

- 单轮 / 多轮 Agent 会话的主控编排：意图识别、路由决策、多态执行、失败自愈与熔断（`graphs/**`）。
- 横切关注点的统一治理：上下文窗口守卫、知识召回注入、人工审批拦截、记忆提交（`graphs/middlewares/**`）。
- 运行时能力的契约化接入与容器装配：`protocols/**` 定义、`app/container.py` 五阶段装配、`api/**` 对外暴露。
- 配置与预算的加载、归一化、环境变量覆盖与两层卡片回退解析（`config/**` + `infra/budget/**`）。
- 持久化、可观测、控制论固化与领域能力组件实现（`infra/**` 运行时子域 + `components/**`）。

**不负责:**

- LangGraph 框架自身实现（`StateGraph`、`CompiledStateGraph`、Checkpointer、`add_messages`/`RemoveMessage`/`GraphInterrupt` 语义由第三方 `langgraph` 库负责，置信度:高）。
- 模型推理与模型服务的可用性治理（由 LLM 网关侧负责，本仓只做调用侧韧性，置信度:高）。
- 知识库页面的撰写与知识沉淀口径（由本 workspace 的 `code-kb` 知识工程流程负责，本仓仅提供 `internal_knowledge` 运行时引擎，置信度:中）。
- 具体垂直业务域的业务规则判定（由 `components/**` 各领域组件与 `docs/spec/**` 中的业务 SPEC 承载，超出通用内核边界，置信度:中）。
- 运行期数据本身（`data/checkpoints/**`、`data/user_memory/**` 属运行产物，非源码资产，置信度:高）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langgraph` / `langchain_core.messages` | 状态图编排、检查点、消息合并与移除 | [[repos/Langgraph/api-depend]] |
| LLM 网关 | 结构化输出与 Function Calling（全链 `ToolCallingLLMProtocol` 透传） | [[repos/Langgraph/api-depend]] |
| Qdrant 向量库 | 知识向量存储与检索 | [[repos/Langgraph/api-depend]] |
| SQLite（`data/checkpoints/agent_threads.sqlite`） | 会话线程检查点与断点恢复 | [[repos/Langgraph/api-depend]] |
| MCP 服务端（`langchain-mcp-adapters>=0.1.0`，可选） | 外部工具能力接入 | [[repos/Langgraph/api-depend]] |
| FastAPI / uvicorn / pydantic v2 / pydantic-settings | HTTP 与 SSE 接入、契约校验、配置加载 | [[repos/Langgraph/api-surface]] |
| 内部子模块（depends-on） | 8 组子模块构成仓库内部的实现依赖 | [[repos/Langgraph/submodules/装配与接入网关/overview]] |
| 运行期数据结构 | 状态、决策、规划事件、恢复载荷等数据模型 | [[repos/Langgraph/data-models]] |

## 相关流程

- 流程候选清单：[[repos/Langgraph/candidate-flow]]（入口级流程的深挖页在 deep-dive 阶段落盘后回填本节链接）
- 入口级主干：一轮会话的 intent → routing → execution → END 主链，及 recovery 自愈重放分支（见 [[repos/Langgraph/candidate-flow]] 中的主图会话条目）
- 流式入口：`POST /v1/agent/chat/stream` 的 SSE 打字机路径（`assemble_dual_graphs` 的流式图）
