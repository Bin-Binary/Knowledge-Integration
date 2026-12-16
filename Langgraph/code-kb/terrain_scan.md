---
info_id: "info_1c0db28652974992"
cognizer_id: "working_memory_agent"
topic: "langgraph_repo_terrain_scan"
source: "chat://runtime/sess_rqvriknimxpjnivu#langgraph_repo_terrain_scan"
trace_id: "tr_fmysgpx5mxpjnpu2"
---

# sess_rqvriknimxpjnivu (langgraph_repo_terrain_scan)

## 核心摘要

> [!abstract] 一句话摘要
> [langgraph_repo_terrain_scan] 来自 `chat://runtime/sess_rqvriknimxpjnivu#langgraph_repo_terrain_scan` 的原始符号切片。

## 原始切片明细

<!-- summary: Langgraph仓库完整地形扫描结果：10顶层目录、技术栈、入口区域、模块清单、子模块候选列表、依赖关系图 -->
# Langgraph 仓库地形扫描完整结果

## 1. 仓库基本信息
- 路径: sources/Langgraph
- 总文件: 237 文件 / 215 .py
- 代码量: 约 24086 行
- 技术栈: Python 3.10+, LangGraph, LangChain (langchain-core/langchain-openai), FastAPI+Uvicorn, Pydantic+pydantic-settings, Qdrant向量库, sentence-transformers, aiosqlite, deepagents, langchain-mcp-adapters
- 入口: main.py → bootstrap.py → app.application.AgentApplication → api/server.py (FastAPI uvicorn)

## 2. 顶层目录结构 (10个目录 + 4个根文件)
```
sources/Langgraph/
├── main.py              # 系统入口，UTF-8注入后启动uvicorn
├── bootstrap.py         # 薄壳，仅导出 AgentApplication
├── requirements.txt     # 22个依赖
├── README.md            # 607行详尽项目文档
├── api/                 # HTTP API层 (FastAPI路由)
├── app/                 # 应用层 (装配/容器/LLM工厂/韧性管道)
├── components/          # 业务组件层 (agents/intent/routing/planning/recovery/reflection/internal_knowledge)
├── config/              # 配置层 (系统配置/业务配置/预算配置)
├── data/                # 运行时数据 (checkpoints/gc_archive/user_memory)
├── graphs/              # 状态图编排层 (master/intent/routing/execution/recovery + middlewares + utils)
├── infra/               # 基础设施层 (15个子模块)
├── protocols/           # 协议层 (依赖倒置契约)
├── schemas/             # 数据模型层
└── spec/                # 规范文档 (6个SPEC md)
```

## 3. 分层架构与依赖方向
```
api (HTTP入口)
 ↓
app (应用装配/容器)
 ├── assembly/stages/ (5阶段装配: 01_core_infra → 02_knowledge_bus → 03_tools → 04_agents_pool → 05_planning_pipe)
 ├── container (CompiledStateGraph容器)
 ├── llm_factory (LLM实例工厂)
 └── resilience_pipeline (韧性管道)
 ↓
graphs (状态图编排)
 ├── master_graph (主控状态图: 意图识别→路由调度→执行→恢复→收尾)
 ├── intent_graph (意图识别子图)
 ├── routing_graph (路由调度子图)
 ├── execution_graph (执行子图)
 ├── recovery_graph (恢复子图)
 ├── state.py (MasterAgentState TypedDict)
 ├── guards.py (图守卫)
 ├── middlewares/ (5个图中间件: base/context_guard/knowledge_rag/memory_commit/route_approval)
 └── utils/stage_compiler.py
 ↓
components (业务组件) ← 通过 protocols 依赖倒置
 ├── agents/ (Agent插件: general_chat/generic_workers/registry)
 ├── intent/ (混合意图识别: hybrid_recognizer)
 ├── routing/ (路由器: router)
 ├── planning/ (规划: dispatcher/plan_solve_agent/registry/strategies/dag_planner/telemetry/step_payload)
 ├── recovery/ (恢复策略: composite/json_heal/user_hint/registry)
 ├── reflection/ (反思agent: agent/budget_miner/subscriber)
 └── internal_knowledge/ (域内知识库: acquisition/memory/organization)
 ↓
infra (基础设施) ← 通过 protocols 依赖倒置
 ├── adapters.py (适配器)
 ├── backends/ (文件系统后端: factory/filesystem/permissions/sandbox/verification/encoding_fallback)
 ├── budget/ (四级预算解析: builder/keys/policy_compiler/resolution/sources)
 ├── checkpoint/ (检查点: backends/deferred/registry)
 ├── cybernetics/ (控制论: activity/pipeline/protocol/snapshot/hooks)
 ├── deepagent/ (深度Agent运行时: factory/runner/spec/pool/subagents/middlewares)
 ├── event_bus/ (事件总线: bus/schemas)
 ├── llm/ (LLM韧性层: adapters/protocols/registry/resilient_model/strategies)
 ├── mcp/ (MCP协议: client_manager/tool_provider)
 ├── maintenance/ (维护: scheduler/session_gc)
 ├── middlewares/ (deepagent桥接中间件: bridge/context_window/telemetry/tool_sanitizer)
 ├── observability/ (可观测性: core/legacy_context/metrics/sinks)
 ├── skills/ (技能加载: catalog_loader/skill_loader)
 ├── tools/ (工具注册: git/memory/readonly_fs/skill_doc/think/cybernetics/registry)
 └── vector/ (向量存储: local_embedder/qdrant_store)
 ↓
protocols (协议契约层 - 最底层，无外部依赖)
 ├── agent.py (AgentPluginProtocol)
 ├── budget.py (预算协议)
 ├── checkpoint.py (检查点协议)
 ├── exception_mapper.py (异常映射协议)
 ├── integration.py (集成协议)
 ├── knowledge.py (知识库协议)
 ├── llm.py (LLM协议)
 ├── model_recovery.py (模型恢复协议)
 ├── observability.py (可观测性协议)
 ├── planner.py (规划器协议)
 ├── recovery.py (恢复策略协议)
 ├── router.py (路由协议)
 ├── skills.py (技能协议)
 ├── tools.py (工具协议)
 └── vector_store.py (向量存储协议)
 ↓
schemas (数据模型 - 最底层)
 ├── api.py (ChatTurnRequest/ChatTurnResponse)
 ├── base.py (BoundaryRequestSchema/DocumentedEnum/ImmutableSchema等)
 ├── context.py (RouteContext)
 ├── integration.py
 └── planning_events.py
 ↓
config (配置层)
 ├── system_config.py (AgentSystemConfig - 286行Pydantic模型)
 ├── business_config.py (业务配置加载)
 ├── execution_budget.py (ExecutionBudgetConfig)
 ├── budget_key_config.py
 └── agent_settings.json
```

## 4. 核心运行时流程
主控状态图 (master_graph.py) 编排5个子图:
1. 意图识别 (intent_graph) → 识别用户意图
2. 路由调度 (routing_graph) → 选择执行路径
3. 执行 (execution_graph) → 调用Agent/规划器执行任务
4. 恢复 (recovery_graph) → 异常自愈
5. 收尾 → 结果汇总

图中间件链: context_guard → knowledge_rag → memory_commit → route_approval

## 5. 装配机制
app/assembly/registry.py 实现自发现阶段装配:
- ContainerAssemblyRegistry.discover() 自动扫描 app/assembly/stages/ 下的模块
- 5个装配阶段按 priority 排序执行:
  - 01_core_infra (核心基础设施)
  - 02_knowledge_bus (知识总线)
  - 03_tools (工具注册)
  - 04_agents_pool (Agent池)
  - 05_planning_pipe (规划管道)
- 各阶段向 AssemblyContext.services 字典写入服务实例

## 6. 子模块候选清单 (12个候选，含中文命名建议)

| # | 子模块 | 路径 | 核心文件数 | 中文命名建议 | 职责 |
|---|---|---|---|---|---|
| 1 | 状态图编排 | graphs/ | 12 | 状态图编排引擎 | master/intent/routing/execution/recovery五子图+中间件链+状态定义 |
| 2 | 协议契约 | protocols/ | 15 | 协议契约层 | 15个Protocol接口，依赖倒置核心 |
| 3 | 应用装配 | app/ | 10 | 应用装配与容器 | 5阶段自发现装配+容器+LLM工厂+韧性管道 |
| 4 | LLM韧性层 | infra/llm/ | 10 | LLM韧性适配层 | 弹性模型+恢复策略+输入消毒+输出修复 |
| 5 | 控制论引擎 | infra/cybernetics/ | 8 | 控制论治理引擎 | 活动治理+基线重注入+维度剪切+快照 |
| 6 | 预算解析 | infra/budget/ | 8 | 四级预算解析器 | 层级键预算+策略编译+多源合并 |
| 7 | 域内知识库 | components/internal_knowledge/ | 20+ | 域内知识库引擎 | 采集(acquisition)+记忆(memory/ops)+组织(organization) |
| 8 | 规划管道 | components/planning/ | 8 | 规划与调度管道 | DAG规划器+任务分发+策略注册+遥测 |
| 9 | 深度Agent运行时 | infra/deepagent/ | 12 | 深度Agent运行时 | 工厂+运行器+规格+池+子Agent+中间件 |
| 10 | 基础设施杂项 | infra/(backends+checkpoint+event_bus+tools+skills+mcp+vector+maintenance+observability) | 30+ | 基础设施服务集 | 文件后端+检查点+事件总线+工具+技能+MCP+向量+维护+可观测 |
| 11 | 反思子系统 | components/reflection/ | 4 | 反思与预算挖掘 | 执行证据→预算卡候选，零LLM自由度 |
| 12 | 恢复策略 | components/recovery/ | 5 | 异常恢复策略集 | 组合恢复+JSON修复+用户提示恢复 |

## 7. 依赖关系图 (mermaid)
```mermaid
graph TD
    subgraph "入口层"
        MAIN[main.py]
        API[api/server.py]
    end
    subgraph "应用层"
        APP[app/application.py]
        ASM[app/assembly<br/>5阶段装配]
        CTN[app/container.py]
        RES[app/resilience_pipeline.py]
    end
    subgraph "编排层"
        MG[master_graph<br/>主控状态图]
        IG[intent_graph]
        RG[routing_graph]
        EG[execution_graph]
        RCG[recovery_graph]
        MW[graphs/middlewares<br/>4个中间件]
    end
    subgraph "组件层"
        AGT[components/agents]
        INT[components/intent]
        RT[components/routing]
        PLN[components/planning<br/>DAG规划器]
        RCV[components/recovery]
        RFL[components/reflection<br/>预算挖掘]
        IK[components/internal_knowledge<br/>采集+记忆+组织]
    end
    subgraph "基础设施层"
        LLM[infra/llm<br/>韧性模型]
        CYB[infra/cybernetics<br/>控制论]
        BUD[infra/budget<br/>预算解析]
        DA[infra/deepagent<br/>深度Agent]
        CPT[infra/checkpoint]
        EBS[infra/event_bus]
        TLS[infra/tools]
        SKL[infra/skills]
        MCP[infra/mcp]
        VEC[infra/vector]
        MNT[infra/maintenance]
        OBS[infra/observability]
        BCK[infra/backends]
    end
    subgraph "契约层"
        PRO[protocols<br/>15个Protocol]
        SCH[schemas<br/>数据模型]
        CFG[config<br/>系统/业务/预算配置]
    end

    MAIN --> API
    MAIN --> APP
    API --> APP
    APP --> ASM
    ASM --> CTN
    ASM --> RES
    CTN --> MG
    MG --> IG
    MG --> RG
    MG --> EG
    MG --> RCG
    MG --> MW
    IG --> INT
    RG --> RT
    EG --> AGT
    EG --> PLN
    EG --> DA
    RCG --> RCV
    MW --> IK
    PLN --> CYB
    PLN --> BUD
    RFL --> BUD
    DA --> TLS
    DA --> SKL
    DA --> MCP
    IK --> VEC
    IK --> EBS
    CTN --> CPT
    CTN --> MNT
    ASM --> LLM
    ASM --> OBS
    ASM --> BCK

    AGT --> PRO
    INT --> PRO
    RT --> PRO
    PLN --> PRO
    RCV --> PRO
    RFL --> PRO
    IK --> PRO
    LLM --> PRO
    CYB --> PRO
    BUD --> PRO
    DA --> PRO
    CPT --> PRO
    EBS --> PRO
    TLS --> PRO
    SKL --> PRO
    MCP --> PRO
    VEC --> PRO
    MNT --> PRO
    OBS --> PRO
    BCK --> PRO

    PRO --> SCH
    PRO --> CFG
    ASM --> CFG
    MG --> SCH
```

## 8. 关键设计模式
1. **依赖倒置(DIP)**: protocols/ 层定义15个Protocol接口，所有跨模块依赖通过Protocol导入
2. **自发现装配**: app/assembly/stages/ 下5个阶段文件自动被发现并按priority排序执行
3. **图中间件链**: graphs/middlewares/ 实现 compose_middlewares 洋葱模型
4. **控制论治理**: infra/cybernetics/ 实现基线重注入+维度剪切+活动治理
5. **四级预算**: infra/budget/ 实现D11~D16层级键预算解析
6. **零LLM反思**: components/reflection/ 纯函数从数值快照推导预算卡候选
7. **韧性模型**: infra/llm/ 实现输入消毒+输出修复+网关400重试+备份模型故障转移
8. **同构记忆**: components/internal_knowledge/memory/ops/ 6个操作(checkpoint/promote/search_read/session_meta/store/user_fact)

## 9. spec/ 规范文档清单
- Agent_Memory_And_Planning_Bus_Spec.md (Agent记忆与规划总线规范)
- Execution_Budget_And_Persistence_Alignment_Spec.md (执行预算与持久化对齐规范)
- Isomorphic_Memory_Engine.md (同构记忆引擎规范)
- Large_Log_Analysis_Spec.md (大日志分析规范)
- architecture_evolution_core_kernel.md (架构演进核心内核规范)
- skills_mcp_integration.md (技能与MCP集成规范)

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
