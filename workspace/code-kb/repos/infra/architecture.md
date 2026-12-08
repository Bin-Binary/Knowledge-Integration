---
title: infra 架构
type: architecture
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - __init__.py:__all__
  - SPEC.md
  - deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
  - backends/permissions.py:WorkspacePathGuard
  - observability/core.py:bind_observability_context()
confidence: high
status: active
---

# infra 架构

> 技术栈：Python + `langchain_core`（模型/工具契约）+ `deepagents`（Agent 图与原生后端契约）；无构建清单文件（无 pyproject/setup）。
> 形状：**一个公共装配面（`__init__.py`）+ 八条能力线（`llm` / `deepagent` / `backends` / `tools` / `mcp` / `skills` / `observability` / `vector`）+ 一层兼容转发（`middlewares/`）**，能力线彼此通过 Protocol 弱耦合，由 `deepagent/factory.py` 在编译期统一编排。

## 架构分层

```mermaid
flowchart TD
    Entry["公共装配面<br/>infra/__init__.py · 25 exports"] --> RT["运行时编排层<br/>deepagent/: spec → factory → runner"]
    Entry --> ADP["模型适配层<br/>adapters.py + llm/"]
    RT --> Ctrl["安全与执行护栏层<br/>backends/ + permissions"]
    RT --> Ext["扩展接入层<br/>tools/ · mcp/ · skills/"]
    ADP --> Res["容灾策略层<br/>ResilientChatModel + strategies/"]
    Res --> Quality["质量与失败语义层<br/>sanitization_pipeline · exceptions · registry_exception_mapper · quality_evaluator"]
    RT --> Obs["横切观测层<br/>observability/ + vector/"]
    Res --> Obs
    Compat["兼容层<br/>middlewares/deepagent_*.py"] -.-> RT
```

| 层 | 目录/文件 | 职责 |
|---|---|---|
| 公共装配面 | `__init__.py` | 六组共 25 个符号的稳定出口：观测、适配器、异常、后端、运行时、扩展 |
| 模型适配层 | `adapters.py`、`llm/` | `HybridLangChainAdapter`/`LangChainStructuredAdapter` 上包裹 `ResilientChatModel` |
| 运行时编排层 | `deepagent/` | `DeepWorkerSpec`（frozen）→ `DeepAgentRuntimeFactory.build_worker()` → `DeepAgentWorkerRunner.run()` |
| 安全与执行护栏层 | `backends/` | `BackendProfile` 画像 → `GuardedFilesystemBackend`/`GuardedLocalSandboxBackend` + `WorkspacePathGuard` |
| 扩展接入层 | `tools/`、`mcp/`、`skills/` | 工具 provider 注册、MCP 客户端、技能目录授权 |
| 容灾策略层 | `llm/resilient_model.py`、`llm/strategies/` | 清洗 / 直调 / 策略接力；备用切换与 400 重试 |
| 质量与失败语义层 | 顶层 5 文件 | 异常族、声明式映射、净化管道、两级评估 |
| 横切观测层 | `observability/`、`vector/` | 上下文绑定、`log_execution`、指标/sink、嵌入与向量库 |
| 兼容层 | `middlewares/deepagent_*.py`、`deepagent_runtime.py` | 指向 `deepagent/` 的转发 shim，保留旧导入路径 |

## 目录结构

```text
infra/
├── __init__.py                 # 公共装配面：6 组 25 项 __all__
├── adapters.py                 # 模型适配双件套（内部包 ResilientChatModel）
├── exceptions.py               # 业务异常族 AgentBusinessError 等
├── default_exception_specs.py  # 9 条声明式映射规格（按优先级）
├── registry_exception_mapper.py# 异常链遍历 → FailureContext
├── sanitization_pipeline.py    # 字符级清洗 + 字节级 JSON 修复
├── quality_evaluator.py        # L1 规则快筛 → L2 语义评分
├── deepagent_runtime.py        # 兼容转发（旧入口）
├── llm/                        # 适配 + 协议 + 注册 + 容灾模型 + strategies/
├── deepagent/                  # spec/factory/runner/subagents + middlewares/
├── backends/                   # factory/permissions/filesystem/sandbox/encoding_fallback
├── tools/                      # registry + git_tools + think_tools
├── mcp/                        # client_manager + tool_provider
├── skills/                     # skill_loader + catalog_loader
├── observability/              # core/legacy_context + metrics/ + sinks/
├── vector/                     # local_embedder + qdrant_store
└── middlewares/                # deepagent_bridge/context_window/telemetry/tool_sanitizer 兼容 shim
```

## 关键架构决策

1. **装配面收窄、能力内聚**：外部只需 `from infra import ...`；深层模块（如 `llm.strategies`）不承诺稳定。
2. **容灾单点下沉**：`build_worker()` 显式丢弃 `backup_model`（`_ = backup_model`），双模型容灾只由 `ResilientChatModel` 承担，避免嵌套重试。
3. **Protocol 弱耦合**：工具/技能接入走 `ToolProviderProtocol` / `SkillCatalogProtocol`（`runtime_checkable`），`infra` 不 import 上层实现。
4. **声明式 + 不可变配置**：`DeepWorkerSpec` 用 `ConfigDict(frozen=True)`；异常映射用冻结 dataclass `ExceptionMappingSpec` 表——配置可测、可 diff。
5. **安全在装配期注入**：守卫不在业务代码里散落，而在 `BackendFactory.create()` 返回的实例内部固定。

## 模块依赖方向

```mermaid
graph LR
    deeagent["deepagent/"] --> llm["llm/"]
    deepagent --> backends["backends/"]
    deepagent --> tools["tools/ · mcp/ · skills/"]
    adapters["adapters.py"] --> llm
    llm --> topq["sanitization/quality/exceptions（顶层）"]
    llm --> observability["observability/"]
    deepagent --> observability
    vector["vector/"] --> llm
```

> 反向依赖仅出现在兼容转发层（`middlewares/`、`deepagent_runtime.py`），不构成业务环。

## 阅读导航

- 仓级总览与职责边界：[[repos/infra/overview]]
- 子模块六件套：[[repos/infra/submodules/deepagent运行时/overview]]、[[repos/infra/submodules/llm容灾适配/overview]]、[[repos/infra/submodules/受控后端与沙箱/overview]]、[[repos/infra/submodules/工具与扩展接入/overview]]、[[repos/infra/submodules/可观测性与向量存储/overview]]、[[repos/infra/submodules/异常映射与净化质量/overview]]
- 对外接口与依赖：[[repos/infra/api-surface]]、[[repos/infra/api-depend]]
- 关键流程：[[repos/infra/candidate-flow]]、[[repos/infra/flows/worker构建与中间件装配/主干流程]]
