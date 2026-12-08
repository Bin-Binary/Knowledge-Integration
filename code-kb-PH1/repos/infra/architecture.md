---
title: infra 基础设施层 · 架构
type: architecture
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/deepagent/middlewares/registry.py
  - sources/infra/llm/registry.py
confidence: high
status: active
tags:
  - infra
  - architecture
  - four-layer
  - middleware
---

# infra 基础设施层 · 架构

结论先行：`infra` 内部呈**三环结构**——门面环（薄垫片）/ 能力环（LLM、后端、工具、观测）/ 编排环（`deepagent` 装配与中间件注册中心）。依赖只能由编排环指向能力环、再到门面环；跨层原语统一用不可变 Pydantic 模型传递。

## 1. 四层隔离中的位置

平台分层 `protocol` → `infra` → `components` → `graphs`，依赖只允许由上层指向下层。`infra` 是唯一被允许接触 `langchain` / `deepagents` 原生类型的层（防腐层 ACL）：上层永远只看到 `infra` 自己的数据契约（`DeepWorkerSpec`、`AgentResponse`、`FailureContext`、`BackendProfile`），底层库升级不外溢。

## 2. 包内三环

- **门面环**：`__init__.py`、`adapters.py`（4 行）、`deepagent_runtime.py`（15 行）、`middlewares/deepagent_*.py`（5~12 行）。只做 re-export，不承载逻辑。
- **能力环**：`llm/`（容灾模型）、`backends/`（执行隔离）、`tools/`+`skills/`+`mcp/`（能力扩展）、`observability/`+`quality_evaluator`+`vector/`（横切观测与检索）。
- **编排环**：`deepagent/{spec,factory,runner,subagents}` 与 `deepagent/middlewares/registry`，是唯一"组装点"。

## 3. 核心运行链路

```mermaid
flowchart TD
    A[graphs: AgentPlugin] -->|RouteContext| B[DeepAgentWorkerRunner.run]
    B --> B1{_compiled_graph 已缓存?}
    B1 -->|否| C[DeepAgentRuntimeFactory.build_worker]
    C --> C1[BackendFactory.create<br/>ephemeral/wiki_restricted/local_sandbox]
    C --> C2[AggregatedToolRegistry<br/>自发现 + inspect 注入]
    C --> C3[_filter_non_conflicting_tools<br/>剔除 DEEPAGENTS_RESERVED_TOOL_NAMES]
    C --> C4[DeepAgentSkillLoader + load_agents_contract]
    C --> C5[build_worker_middlewares<br/>max_rounds=55]
    C --> C6[prepare_subagents<br/>子体 max_rounds=8]
    C --> D[create_deep_agent 编译 LangGraph 图]
    D --> B1
    B1 -->|是| E[graph.ainvoke messages]
    E --> F[guard → telemetry → context_window → tool_sanitizer]
    F --> G[ResilientChatModel 模型轮次]
    G --> H[受控后端执行工具调用]
    H --> G
    G --> I[_extract_steps_and_answer<br/>ToolMessage→AgentStep]
    I --> J[AgentResponse COMPLETED]
    F --> K[异常: map_deepagent_exception → DeepAgentExecutionError]
```

中间件默认洋葱顺序由 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 声明：`guard → telemetry → context_window → tool_sanitizer`，最内层才是 `ResilientChatModel`。主智能体与每个内部子智能体**同构装配**（作用域名 `worker` / `worker/subagent`），但子体只继承只读白名单工具。详见 [[repos/infra/flows/DeepAgent端到端执行流程/主干流程]]。

## 4. 四条主干行为

**启动装配**：`build_worker` 依次建后端 → 聚合工具（`ToolProviderCatalog` 递归 `pkgutil.walk_packages` 发现、`inspect.signature` 按名注入依赖）→ 过滤与 DeepAgents 原生重名的工具 → 解析技能目录并把 `{{WORKSPACE_ROOT}}` 渲染进 system prompt → 编译图。图只编译一次并被 runner 缓存（懒加载单例）。

**请求执行**：`run()` 装配输入消息（`safe_history[-6:]` + RAG 上下文 + 当前输入）→ `ainvoke` → 从 `ToolMessage`/`AIMessage.tool_calls` 还原 `AgentStep` 轨迹（observation 截断 2000）→ 空结果补 `deepagent_direct_reply` → 返回 `AgentResponse`。

**异常降级**：`GraphInterrupt`/`Interrupt` 严格透传（绝不吞人工审批）；其余异常经声明式映射转 `DeepAgentExecutionError` 交上游 recovery；`backends` 内的越权/IO 异常降级为**结构化错误字符串**回给 LLM 自纠偏，不炸穿状态图。见 [[repos/infra/submodules/异常体系与声明式映射/overview]]。

**模型容灾**：容灾被下沉到 `ResilientChatModel` 一处：主调用失败 → 按策略顺序（瞬态网关 400 原地重试 1 次 → 主备切换）单次传递、不叠加重试，因此主/子智能体零重复容灾代码。见 LLM 容灾自愈流程（待深挖）。

## 5. 设计不变量

1. **门面永不承载实现**：改实现不得改门面签名。
2. **契约只增不改**：`DeepWorkerSpec` 新增字段必带安全默认值（如 `enable_in_task_compaction=True`、`in_task_keep_recent=12`）。
3. **声明式优于硬编码**：中间件、工具、异常规则、指标算子、技能全部靠注册中心或文件系统发现，新增能力零侵入（OCP）。
4. **中间件条件可缺省**：builder 允许返回 `None`（关闭压缩则不装 `context_window`；无 `effective_ws` 则不装 `tool_sanitizer`）。
5. **控制流异常不可吞**：`Interrupt` 类永远透传。
6. **越权不抛穿**：后端错误必须转结构化结果，保住 Agent 自恢复能力。

## 来源

`sources/infra/SPEC.md`、`sources/infra/deepagent/factory.py:build_worker`、`sources/infra/deepagent/runner.py:ensure_compiled`、`sources/infra/deepagent/runner.py:run`、`sources/infra/deepagent/subagents.py:prepare_subagents`、`sources/infra/deepagent/subagents.py:build_worker_middlewares`、`sources/infra/deepagent/middlewares/registry.py:DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`、`sources/infra/backends/factory.py:BackendFactory.create`
