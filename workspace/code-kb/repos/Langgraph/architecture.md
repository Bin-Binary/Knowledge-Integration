---
title: Langgraph 架构
type: architecture
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
---

# Langgraph 架构

> 技术栈：Python 3.10+ / FastAPI + SSE / LangGraph `StateGraph` / Pydantic v2 + pydantic-settings / SQLite 检查点 / Qdrant 向量库 / 可选 `langchain-mcp-adapters`。
> 分层：接入网关 → 装配容器 → 图内核与洋葱中间件 → 契约与配置 → 基础设施与运行时治理 → 领域能力组件；依赖方向单向向下，只有装配层允许「知道全部」。
> 最重要入口：`main.py` → `bootstrap` → `AgentApplication.from_config_files()` → `assemble_dual_graphs()` → `ContainerAssemblyRegistry.run_all()`（5 个装配阶段）→ `build_master_agent_graph()`。

## 架构分层

```mermaid
flowchart TD
    API["接入网关层 api/: FastAPI 路由 /health·/v1/agent/chat·/v1/agent/chat/stream·/v1/ops/observability, CORS 与 trace_id 中间件"]
    APP["运行时门面层 app/: AgentApplication 入站清洗、可观测上下文绑定、双图装配、轮次历史裁剪"]
    ASSEMBLY["装配容器层 app/assembly/ + container.py + bootstrap.py: 五阶段 DI 装配 01_core_infra→05_planning_pipe"]
    KERNEL["图编排内核层 graphs/: 4+1 主控状态图, MasterAgentState, 条件边决策, 自愈熔断"]
    MWLAYER["图中间件层 graphs/middlewares/: 洋葱 AOP, context_guard→knowledge_rag→route_approval→memory_commit"]
    CONTRACT["契约层 protocols/ + schemas/: Protocol 依赖倒置契约源与不可变 Pydantic 数据模型"]
    CONFIG["配置与预算层 config/ + infra/budget/: JSON 配置加载、环境变量覆盖、两层预算卡片解析"]
    INFRA["基础设施适配层 infra/: LLM 网关切面、工具、MCP、Skill、向量库、文件系统沙箱、事件总线"]
    RUNTIME["运行时治理层 infra/checkpoint·maintenance·observability·cybernetics: 持久化、会话 GC、指标看板、控制论固化"]
    DOMAIN["领域能力组件层 components/: 多态执行器池、DAG 规划与接力、意图、路由、自愈、复盘、故障分诊、内部知识引擎"]

    API --> APP
    APP --> ASSEMBLY
    ASSEMBLY --> KERNEL
    ASSEMBLY --> MWLAYER
    ASSEMBLY --> CONFIG
    ASSEMBLY --> INFRA
    ASSEMBLY --> RUNTIME
    ASSEMBLY --> DOMAIN
    MWLAYER --> KERNEL
    KERNEL --> CONTRACT
    KERNEL --> RUNTIME
    MWLAYER --> CONTRACT
    CONFIG --> CONTRACT
    INFRA --> CONTRACT
    RUNTIME --> CONTRACT
    DOMAIN --> CONTRACT
    DOMAIN --> INFRA
    DOMAIN --> RUNTIME
```

分层演进注记（去留矩阵，来自 `docs/spec/architecture_evolution_core_kernel.md` v3.1 与源码核对）：原 `persistence_graph.py` 已拆为入口中间件 `context_guard` + 出口中间件 `memory_commit`；原 `governance_graph.py` 已拆为执行前 `route_approval` + 执行器内工具审批（`metadata["requires_approval"]` 触发 `interrupt()`）；原 `knowledge_graph.py` 已拆为 `knowledge_rag` 中间件 + 知识型执行器；`stage_compiler.py` 已下沉到 `graphs/utils/`；主图永久保留 4+1 核心（intent/routing/execution/recovery）并已封版。

## 目录结构

```
Langgraph/
├── main.py                  # 进程入口: bootstrap 装配后由 uvicorn 挂载 api/server.py 的 router
├── bootstrap.py             # 启动引导: 读取配置、初始化容器与运行时门面
├── requirements.txt         # 依赖清单（含可选 langchain-mcp-adapters、qdrant 等）
├── api/                     # 接入网关: server.py(316 行)、ops_router.py(79 行)、middlewares.py
├── app/                     # 运行时门面与装配容器
│   ├── application.py       # AgentApplication(400 行): 入站清洗、双图装配、会话轮次驱动
│   ├── container.py         # 组合根(120 行): 五阶段 DI 与中间件列表组装
│   ├── assembly/            # registry.py、param_binding.py、stages/01_core_infra..05_planning_pipe
│   └── llm_factory.py       # 模型工厂: 按配置产出 ToolCallingLLMProtocol 实现
├── graphs/                  # 图编排内核: master_graph/state/intent/routing/execution/recovery
│   ├── guards.py            # 熔断与恢复上限守卫（DEFAULT_MAX_RECOVERY_ATTEMPTS）
│   ├── middlewares/         # 洋葱管线: base/context_guard/knowledge_rag/route_approval/memory_commit
│   └── utils/stage_compiler.py  # 阶段编译: 节点与条件边编译
├── protocols/               # 协议契约(14): llm/agent/routing/recovery/budget/persistence/vector_store/...
├── schemas/                 # 不可变数据模型(10): api/context/decision/execution/plan/planning_events/...
├── config/                  # 配置与预算: system_config/business_config/execution_budget/... + 7 个 JSON
├── infra/                   # 基础设施与运行时治理(26 子域)
│   ├── llm/                 # 模型网关洋葱切面与 8 类韧性策略
│   ├── backends/            # 文件系统/沙箱/权限/校验/编码兜底
│   ├── tools/               # 内置工具: cybernetics/git/memory/readonly_fs/skill_doc/think/registry
│   ├── mcp/  skills/  vector/  deepagent/  event_bus/  # 外部能力适配
│   ├── budget/              # 预算键、策略编译、解析与 policy_seed/wiki_card 来源
│   ├── checkpoint/          # 检查点后端、延迟保存、注册表
│   ├── maintenance/         # 会话 GC 与调度
│   ├── observability/       # 指标注册、日志上下文、香农熵、HTML 看板 sink
│   └── cybernetics/         # 过程固化、基线重注入、hook 注册与快照
├── components/              # 领域能力组件(8 组)
│   ├── agents/              # 多态执行器池与注册表
│   ├── planning/            # dispatcher/plan_solve_agent/relay_handler/step_runner/strategies/dag_planner
│   ├── intent/  routing/  recovery/  reflection/  # 意图、路由、自愈、复盘
│   ├── incident_triage/     # 故障分诊(stages/ + strategies/ + configs/)
│   └── internal_knowledge/  # 内部同构记忆与知识引擎(engine/acquisition/application/organization/memory/storage/schemas)
├── docs/spec/               # 12 篇设计 SPEC 与长程分析报告（非运行时代码）
├── tests/                   # 10 个冒烟/端到端测试
└── code-kb/                 # 源仓自带既有笔记(terrain_scan.md)，非本知识库内容，不作证据
```

## 构建体系

- 构建系统：**Python 打包（无编译步骤）**，依赖清单见 `requirements.txt`（含可选的 `langchain-mcp-adapters>=0.1.0`、`qdrant`、`pydantic-settings`），包元数据见 `pyproject.toml`。
- 入口脚本：`python main.py` → `bootstrap` 完成装配 → `uvicorn` 挂载 `api/server.py:router`（含 `/health`、`/v1/agent/chat`、`/v1/agent/chat/stream` 与运维路由 `/v1/ops/observability/{inspect,report}`）。
- 配置来源：`config/*.json`（agent_settings、budget_policy、complexity_policy、integrationagent、intent_catalog、route_catalog、task_type_catalog）+ 环境变量覆盖（`SERVER_` / `KNOWLEDGE_` / `OPENAI_API_KEY`，以及 `AGENT_CONFIG_PATH`、`AGENT_INTENT_CATALOG_PATH`、`AGENT_ROUTE_CATALOG_PATH` 的配置文件定位）。
- 发布形态：单进程 FastAPI 服务（Agent 运行时内核），无多发布包划分；运行期数据落 `data/checkpoints/`（SQLite 线程检查点）与 `data/user_memory/`（L3 用户记忆）。
- 测试基线：`tests/` 下 10 个冒烟与端到端用例（预算动态分配、控制论治理、事件驱动规划、故障分诊、同构记忆、L3 用户记忆、向量端到端、可观测、限额基线等）。

## 核心模块（仓库路由）

| 模块 | 目录位置 | 职责 | 子模块设计页 |
|---|---|---|---|
| 装配与接入网关 | `main.py`、`bootstrap.py`、`app/**`、`api/**` | 唯一组合根：五阶段 DI 装配、HTTP/SSE 接入、会话轮次驱动、入站清洗与可观测上下文绑定 | [[repos/Langgraph/submodules/装配与接入网关/overview]] |
| 图编排内核 | `graphs/*.py`、`graphs/utils/stage_compiler.py` | 封版的 4+1 主控状态图、状态契约 `MasterAgentState`、条件边决策与自愈熔断 | [[repos/Langgraph/submodules/图编排内核/overview]] |
| 图中间件管线 | `graphs/middlewares/**` | 洋葱 AOP 管线：上下文守卫、知识召回、人工审批、记忆提交；统一异常边界并放行 `GraphInterrupt` | [[repos/Langgraph/submodules/图中间件管线/overview]] |
| 契约与协议层 | `protocols/**`、`schemas/**` | 依赖倒置的唯一契约源与不可变数据模型，仓库内无上游依赖（叶节点） | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| 配置与预算治理 | `config/**`、`infra/budget/**` | 配置加载与归一化、环境变量覆盖、两层预算卡片编译与回退种子 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |
| 基础设施适配层 | `infra/llm`、`infra/backends`、`infra/tools`、`infra/mcp`、`infra/skills`、`infra/vector`、`infra/deepagent`、`infra/event_bus` | 外部世界的唯一出口：模型网关洋葱切面、工具/MCP/Skill、向量库、沙箱文件系统、事件总线 | [[repos/Langgraph/submodules/基础设施适配层/overview]] |
| 运行时治理与持久化 | `infra/checkpoint`、`infra/maintenance`、`infra/observability`、`infra/cybernetics`、`infra/quality_evaluator.py` | 检查点后端与延迟保存、会话 GC、指标与 HTML 看板、控制论 process→event 固化与基线重注入 | [[repos/Langgraph/submodules/运行时治理与持久化/overview]] |
| 领域能力组件 | `components/agents`、`planning`、`intent`、`routing`、`recovery`、`reflection`、`incident_triage`、`internal_knowledge` | 多态执行器池、跨领域 DAG 规划与接力、意图/路由/自愈/复盘组件、故障分诊、内部同构记忆引擎 | [[repos/Langgraph/submodules/领域能力组件/overview]] |

**关联页:**

- 仓级定位与职责边界：[[repos/Langgraph/overview]]
- 流程候选与入口清单：[[repos/Langgraph/candidate-flow]]
- 对外接口面：[[repos/Langgraph/api-surface]]；外部依赖明细：[[repos/Langgraph/api-depend]]
- 关键数据模型：[[repos/Langgraph/data-models]]
- 约束与已发现偏差（含 SPEC 与源码漂移、`app/container.py` 中间件构造签名不一致线索）：[[repos/Langgraph/constraints]]
- 跨仓契约在 global-relate 阶段提升到 `global/contracts/`（HTTP/SSE 接入契约、检查点持久化契约、MCP 工具调用契约），本仓只保留 producer/consumer 侧证据。
