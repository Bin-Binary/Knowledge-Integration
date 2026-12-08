---
title: infra 基础设施层 · 概览
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/__init__.py
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/backends/factory.py:BackendFactory
  - sources/infra/deepagent/middlewares/registry.py
confidence: high
status: active
depends-on: []
tags:
  - infra
  - langgraph
  - deepagents
  - backend
  - middleware
  - observability
---

# infra 基础设施层 · 概览

结论先行：`infra` 是 LangGraph 应用的**底层基础设施层（L3）**，只提供可复用底座能力——LLM 交互适配与统一容灾、DeepAgents 运行时装配、受控文件/沙箱后端、正交横切中间件、声明式异常映射、可观测性、工具自发现注册、技能与 MCP 扩展、向量检索。上层 `components` / `graphs` 只允许从 `infra` 顶层导入符号。

## 1. 职责边界

**做**：模型容错（主备切换、网关瞬态 400 原地重发、JSON 自愈）；运行时装配（`DeepWorkerSpec` → 后端 + 工具 + 技能 + 中间件链 → 编译图）；执行隔离（路径白名单、敏感文件黑名单、越权返回结构化错误而非抛穿状态图）；异常标准化（`ExceptionMappingSpec` → `FailureContext` → `DeepAgentExecutionError`）。

**不做**：不定义业务流程、不做路由决策与节点编排（属 `graphs`）、不实现业务异常语义（只做映射）、不持有会话/业务状态、不直连外部业务系统。详细分层不变量见 [[repos/infra/architecture]]。

## 2. 目录地形（以代码为准）

```text
infra/
├── __init__.py                  # 包门面：默认 PYTHONUTF8=1 + 聚合公共导出
├── adapters.py                  # 4 行兼容门面 → infra/llm/adapters.py
├── deepagent_runtime.py         # 15 行兼容门面 → infra/deepagent/*
├── sanitization_pipeline.py     # 输入清洗 + 网关字节流 JSON 修复
├── exceptions.py                # AgentBusinessError 及 5 个业务异常
├── registry_exception_mapper.py # 声明式异常映射引擎
├── default_exception_specs.py   # 默认优先级映射表
├── quality_evaluator.py         # 两级质量评估器
├── llm/                         # adapters / protocols / registry / resilient_model / strategies/*
├── deepagent/                   # spec / factory / runner / subagents + middlewares/
├── backends/                    # factory / filesystem / sandbox / permissions / encoding_fallback
├── middlewares/                 # 四个 5~12 行门面（实现已迁至 deepagent/middlewares/）
├── tools/                       # registry / think_tools / git_tools
├── skills/                      # skill_loader / catalog_loader
├── mcp/                         # client_manager / tool_provider
├── observability/               # core / legacy_context / metrics/ / sinks/
└── vector/                      # local_embedder / qdrant_store
```

`middlewares/` 与 `vector/` 无 `__init__.py`（命名空间包）；`tools/batch_file_tools.py`、`tools/builtin_tools.py`、`skills/script_tool_factory.py`、`skills/tool_provider.py` 仅有 `.pyc` 残留、源码已下线。

## 3. 子模块索引

| 子模块页面 | 覆盖源码 | 一句话职责 |
| :--- | :--- | :--- |
| [[repos/infra/submodules/受控文件后端与路径安全/overview]] | `backends/` | 三档 `BackendProfile` 选路 + 唯一路径白名单校验点 |
| [[repos/infra/submodules/DeepAgent运行时装配/overview]] | `deepagent/{spec,factory,runner,subagents}` | 从 `DeepWorkerSpec` 到可执行 LangGraph 图 |
| [[repos/infra/submodules/横切中间件链/overview]] | `deepagent/middlewares/`、`middlewares/` | 声明式注册中心装配 guard/telemetry/context_window/tool_sanitizer |
| [[repos/infra/submodules/LLM容灾适配/overview]] | `llm/`、`sanitization_pipeline.py` | `ResilientChatModel` 洋葱底座 + 策略插拔 + 结构化输出适配 |
| [[repos/infra/submodules/异常体系与声明式映射/overview]] | `exceptions.py` 等 3 件 | 业务异常语义 → `FailureContext` 的声明式映射 |
| [[repos/infra/submodules/工具技能与MCP扩展/overview]] | `tools/`、`skills/`、`mcp/` | 工具自发现 + 按 agent 过滤 + SKILL.md 目录 + MCP 桥接 |
| [[repos/infra/submodules/可观测性与向量检索/overview]] | `observability/`、`quality_evaluator.py`、`vector/` | 上下文绑定/状态上报/指标 sink 与本地向量检索 |

## 4. 入口文件

- 包门面 `infra/__init__.py`：导入即 `os.environ.setdefault("PYTHONUTF8", "1")`，再聚合导出 observability 与各公共 API——这是上层唯一合法导入面，内部结构调整靠门面隔离。
- 运行时入口：`infra/deepagent/factory.py`（`DeepAgentRuntimeFactory`）→ `infra/deepagent/runner.py::DeepAgentWorkerRunner.run()`。
- 兼容入口：`adapters.py`、`deepagent_runtime.py`、`middlewares/deepagent_*.py`。

## 5. 覆盖范围与已知滞后

本知识库覆盖全部 8 个子包与 6 个顶层模块（见目录地形）。README 与代码不一致处以代码为准，典型差异：中间件实现已迁入 `deepagent/middlewares/`；`observability` 实为包而非单文件；工具 Provider 实为 3 个注册点（`think_tools`=10、`git_tools`=20、`mcp_tools`=30）；README 未提及 4 个仅存 `.pyc` 的下线模块。

## 来源

`sources/infra/README.md`、`sources/infra/SPEC.md`、`sources/infra/__init__.py:main`、`sources/infra/adapters.py:main`、`sources/infra/deepagent_runtime.py:main`、`sources/infra/deepagent/README.md`
