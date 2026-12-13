---
title: infra 仓库总览
type: overview
repo: infra
created: 2026-06-10
updated: 2026-06-10
confidence: medium
status: active
sources:
  - sources/infra/README.md
  - sources/infra/README.md:三层分层说明
  - sources/infra/__init__.py
  - sources/infra/deepagent_runtime.py
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/middlewares/model_failover.py:ModelFailoverMiddleware
  - sources/infra/exceptions.py
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper.map()
  - sources/infra/observability.py
  - sources/infra/mcp/client_manager.py:McpClientManager
  - sources/infra/skills/catalog_loader.py:SkillCatalog
  - sources/infra/vector/qdrant_store.py
  - sources/infra/quality_evaluator.py:TwoStageQualityEvaluator
---

# infra 仓库总览

`infra` 是 **DeepAgents 智能体运行时基础设施库**：它把 LangGraph / DeepAgents 的裸 API 收敛成一套「配置规范 → 受控装配 → 受控执行 → 韧性/可观测保障」的运行时，供上层各业务 agent 复用。它本身**不是服务、不是 CLI、不是可执行程序**，而是一个被 import 的 Python 包门面。

本页是本仓的知识库入口：给出仓定位、模块定义、职责边界与依赖边界；逻辑视图与仓库路由链见 [[repos/infra/architecture]]。

**技术栈**：纯 Python。依赖 `langchain` / `langgraph` / `deepagents` / `pydantic` / `qdrant-client` / `sentence-transformers` / `langchain-mcp-adapters`。

**工程形态判断**：根目录仅有 `__init__.py` + `SPEC.md` + `README.md`，**无** `CMakeLists.txt` / `Makefile` / `conanfile.*` / `vcpkg.json` / `package.json` / `go.mod` / `Cargo.toml`，故不适用"C/C++ 优先"与"多包管理器"路径，按 Python 库门面 + 工厂 + 运行器三件套处理。

## 一、仓库定位

| 维度 | 结论 |
|---|---|
| 形态 | Python 库（被 import 的基础设施包），无 `main.*`、无 CLI 入口 |
| 入口模式 | 「库门面（`__init__.py`）+ 工厂（`DeepAgentRuntimeFactory` / `BackendFactory`）+ 运行器（`DeepAgentWorkerRunner`）」 |
| 核心价值 | 把 DeepAgents 运行时的不确定面（模型抖动、工具自发现、文件/Shell 越权、异常语义不一致、上下文爆窗）收敛为可控、可观测、可测试的少数几个公共对象 |
| 使用方式 | 调用方构造 `DeepWorkerSpec` → `build_worker()` 得编译后的图 → `runner.run(route_context, thread_id)` 执行 |
| 环境契约 | 包导入期注入 `PYTHONUTF8=1`，统一 Windows/Linux 下的文本编码行为 |

## 二、模块定义

按"包门面层 / 能力域子包 / 横切基础设施"三层组织，共 12 个逻辑模块：

| # | 模块 | 落点 | 职责 |
|---|---|---|---|
| 1 | 包门面与公共 API | `__init__.py`、`deepagent_runtime.py` | 统一导出公共对象；`deepagent_runtime.py` 为向后兼容重导出垫片；导入期注入 `PYTHONUTF8=1` |
| 2 | 运行时配置规范 | `deepagent/spec.py` | `DeepWorkerSpec`（frozen）描述一个 worker 的全部可配项；`ResilientChatModel` 等韧性包装类型定义 |
| 3 | 装配工厂与执行器 | `deepagent/factory.py`、`deepagent/runner.py` | `build_worker(spec)` 完成编译装配；`run(route_context, thread_id)` 懒加载图并驱动多轮执行 |
| 4 | 子智能体与中间件洋葱 | `deepagent/subagents.py` | 子智能体定义、`AGENTS.md` 占位符渲染、中间件链组装顺序 |
| 5 | 受控后端 | `backends/filesystem.py`、`backends/sandbox.py`、`backends/permissions.py`、`backends/encoding_fallback.py`、`backends/factory.py` | 文件系统与 Shell 的受控实现：路径三重校验、权限守卫、编码降级、`BackendFactory` 三模式选择 |
| 6 | 韧性中间件族 | `middlewares/model_failover.py`、`middlewares/local_json_healer.py`、`middlewares/deepagent_bridge.py`、`middlewares/context_window.py`、`middlewares/telemetry.py`、`middlewares/tool_sanitizer.py` | 模型灾备切换、本地 JSON 容错修复、上下文滑窗折叠、工具入参清洗、遥测打点 |
| 7 | 输入清洗管道 | `sanitization_pipeline.py` | 进入 LLM 前的消息/结构清洗与 JSON 修复管道 |
| 8 | 工具自发现 | `tools/registry.py`、`tools/git_tools.py` | `@register_provider` 递归发现 + `inspect.signature` 依赖注入；提供 9 个受控 Git 工具；按 agent 名聚合工具并做保留名过滤 |
| 9 | 技能目录 | `skills/catalog_loader.py`、`skills/skill_loader.py` | 解析技能 `integration.json` 与 `*/SKILL.md` frontmatter，做权限隔离，转换为 DeepAgents 虚拟根 `/skills` 视图 |
| 10 | MCP 接入 | `mcp/client_manager.py`、`mcp/tool_provider.py` | MCP 客户端连接池（`stdio` / `sse` / `streamable_http` 自动降级），远程工具拉取与注册 |
| 11 | 统一异常 | `exceptions.py`、`registry_exception_mapper.py`、`default_exception_specs.py` | 声明式异常规格 → 注册表映射 → `FailureContext` → `DeepAgentExecutionError`；`GraphInterrupt` 严格透传 |
| 12 | 可观测性与质量 | `observability.py`、`vector/local_embedder.py`、`vector/qdrant_store.py`、`quality_evaluator.py` | contextvars 链路上下文、日志脱敏、`log_execution` / `emit_component_status`；本地嵌入 + Qdrant 向量库；两阶段质量评估（L1 零 Token 快筛 / L2 语义评分） |

## 三、职责边界

**本仓负责（in scope）**

- 把「一份配置」编译成可执行的 DeepAgents worker 图（装配、中间件顺序、技能/工具挂载）。
- 提供**受控**的文件系统与 Shell 后端：越权路径拒绝、编码降级、超时熔断、输出截断、结构化错误回灌给 LLM。
- 提供模型调用的韧性保障：瞬态错误原地重发、备用模型切换、JSON 容错修复。
- 统一异常语义与可观测性打点，使上层 agent 只面对少数几个稳定异常类型与稳定日志字段。
- 提供技能目录加载、工具自发现、MCP 远程工具接入的统一注册入口。

**本仓不负责（out of scope）**

- 不实现业务 agent 的提示词、业务技能与业务工具语义——这些由调用方（各垂直领域 agent 仓）提供。
- 不做 HTTP 服务暴露、不做任务调度、不做数据持久化业务语义。
- 不替代 `langchain` / `langgraph` / `deepagents` 的底层能力，只在其上做收敛与护栏。
- 第三方依赖自身实现（`qdrant-client`、`sentence-transformers` 等）不纳入本仓模块边界。

## 四、上下文与依赖边界

**上游（使用本仓）**：垂直领域 agent 实现，通过 `DeepWorkerSpec` + `build_worker()` + `runner.run()` 三个公共对象使用本仓；技能/提示词通过 `AGENTS.md` 占位符与技能目录注入。

**下游（本仓依赖）**

| 依赖 | 用途 | 边界说明 |
|---|---|---|
| `deepagents` / `langgraph` | Agent 图、中间件、状态机 | 本仓的装配与执行建立在其 `create_deep_agent()` 之上 |
| `langchain` | 模型与工具抽象（`BaseChatModel`、tool 协议） | 模型韧性包装以 `BaseChatModel` 为契约面 |
| `pydantic` | 配置规范与数据结构校验 | `DeepWorkerSpec` 等 frozen 模型 |
| `langchain-mcp-adapters` | MCP 工具适配 | 与 `mcp/client_manager.py` 连接池配合 |
| `sentence-transformers` | 本地嵌入模型（`BAAI/bge-small-zh-v1.5`） | 用于技能/文档检索侧，不参与主执行路径 |
| `qdrant-client` | 向量库客户端（COSINE 相似度） | 检索可选能力，缺失时不影响主流程 |

**外部系统边界**：文件系统（经 `WorkspacePathGuard` 收窄的工作区）、子进程 Shell（经受控 sandbox 收窄）、MCP Server（stdio / SSE / streamable HTTP 三种传输）、Qdrant 实例。

## 五、相关页面

- 逻辑视图、分层架构图与路由链：[[repos/infra/architecture]]
- 子模块细节（后续 stage 产出）：`repos/infra/submodules/{topic}/overview.md`
- 流程深挖（后续 stage 产出）：`repos/infra/flows/{topic}/主干流程.md`
- 契约与数据结构（后续 stage 产出）：`repos/infra/api-surface.md`、`repos/infra/api-depend.md`、`repos/infra/data-models.md`

## 六、证据与置信度说明

`confidence: medium`。本页基于 `README.md`（全量阅读）与仓库根目录清单，以及针对模块职责的定向源码确认（工厂/运行器/注册表/中间件/异常/可观测性/后端/技能/MCP/向量各取代表性符号）。**未**逐行核对每个文件全部分支，因此：

- 模块划分与依赖方向的结论为高可信；
- 具体中间件链的**精确顺序**、`BackendFactory` 三模式的具体判据、异常规格表的完整条目，需在 `submodules` / `deep-dive` stage 逐层确认，届时将回写本页。
