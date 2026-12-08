---
title: infra 对外接口
type: api-surface
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/__init__.py:__all__
  - infra/backends/__init__.py:__all__
  - infra/deepagent/__init__.py:__all__
  - infra/llm/__init__.py:__all__
  - infra/tools/__init__.py:__all__
  - infra/mcp/__init__.py:__all__
  - infra/skills/__init__.py:__all__
  - infra/observability/__init__.py:__all__
confidence: medium
status: active
---

# infra 对外接口

> `infra` 是进程内 Python 库，无 HTTP/RPC/MQ 端点；对外接口面 = 顶层门面 `infra/__init__.py` 的 `__all__` 与各子包 `__init__.py` 的导出符号（构造/调用即"入参"，返回值即"出参"）。

## 对外接口

### 顶层门面 `infra/__init__.py`

| 分组 | 导出符号 | 协议 | 入口签名（示例/推断） | 说明 |
|---|---|---|---|---|
| 观测 | `setup_global_observability_logging` / `bind_observability_context` / `reset_observability_context` / `log_execution` / `emit_component_status` | Python import | `bind_observability_context(trace_id=..., session_id=..., is_verbose=...) -> tokens` | 基于 contextvars 的协程安全上下文 |
| 适配 | `LangChainStructuredAdapter` / `HybridLangChainAdapter` | Python import | `HybridLangChainAdapter(llm)`；`generate_with_tools(...)` | 结构化输出 / 流式+工具调用复合 |
| 异常 | `AgentBusinessError`、`LowConfidenceIntentError`、`StructuredOutputError`、`KnowledgePipelineError`、`ModelServiceUnavailableError`、`SkillAccessDeniedError` | Python import | — | 统一业务异常体系 |
| 运行时 | `DeepWorkerSpec`、`DeepAgentWorkerRunner`、`DeepAgentRuntimeFactory`、`extract_chat_models` | Python import | `DeepAgentWorkerRunner(spec, llm_client=..., tool_registry=..., skill_catalog=..., exception_mapper=..., sanitizer=...)`；`await runner.run(route_context, thread_id="...")` | 门面只导出 4 个运行时符号 |
| 后端 | `BackendFactory`、`BackendProfile`、`GuardedFilesystemBackend`、`GuardedLocalSandboxBackend`、`WorkspacePathGuard` | Python import | `BackendFactory.create(profile=..., workspace_root=..., allowed_roots=(...), enable_shell=..., shell_timeout_sec=...)` | 三种 profile |
| 技能 | `SkillCatalog`、`DeepAgentSkillLoader` | Python import | — | 文件系统即插件 |
| MCP | `McpClientManager` | Python import | — | 连接池管理器 |

### 子包级增量导出（门面未包含的符号）

| 子包 | 额外导出 | 说明 |
|---|---|---|
| `infra.backends` | `PathAccessRule`、`WIKI_THREE_STAGE_RULES`、`DEFAULT_DENIED_PATTERNS` | 声明式访问规则与默认黑名单；导入时注入 `PYTHONUTF8`/`PYTHONIOENCODING` 并在 win32 下 `reconfigure` 输出流 |
| `infra.llm` | `ResilientChatModel`、`ModelRecoveryRegistry`、`DEFAULT_MODEL_RECOVERY_ORDER`、`ModelRecoveryContext`、`InputSanitizerProtocol`、`OutputPostProcessorProtocol`、`ModelRecoveryStrategyProtocol`、`Utf8ControlCharSanitizer`、`L1StructuredJsonHealer`、`TransientGateway400RetryStrategy`、`BackupModelFailoverStrategy`、`DEFAULT_FAILOVER_EXCEPTIONS`、`try_heal_structured_output` | 容灾策略全家桶 |
| `infra.tools` | `ToolProviderProtocol`、`ToolProviderCatalog`、`ToolProviderSpec`、`AggregatedToolRegistry`、`GitToolProvider`、`ThinkToolProvider` | 入口：`AggregatedToolRegistry.build_from_catalog(allowed_roots=[...], allowed_agents=None)` → `await get_tools_for_agent(agent_name=...)` |
| `infra.mcp` | `McpToolProvider` | 与 `McpClientManager` 配套 |
| `infra.observability` | `EvaluationObservation`、`EvaluationObservabilityDecorator`、`MetricCalculatorProtocol`、`MetricRegistry`、`ObservationSinkProtocol`、`SinkRegistry`、`VisualizableProtocol` + `legacy_context` 全部导出（去重合并） | 观测扩展协议 |

## 备注

- **门面缺口**：根 `__init__.py` 未重导出 `infra.tools`、`infra.llm`、`infra.middlewares`、`infra.vector`、`infra.adapters`（`adapters` 仅通过 `infra.adapters` 路径访问），上层需按子包路径导入。
- **兼容垫片**：`infra/deepagent_runtime.py` 为向后兼容重导出层，委派至 `infra.deepagent`，存量调用方零改动。
- 所有跨出 `infra` 边界的数据应为平台自有不可变 Pydantic 模型，禁止直接外泄 `deepagents`/`langchain` 原生类型。
