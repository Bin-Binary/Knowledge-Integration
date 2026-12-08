---
title: infra 依赖关系
type: api-depend
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/mcp/client_manager.py:McpClientManager._build_client_config()
  - sources/infra/vector/qdrant_store.py:QdrantVectorStore()
  - sources/infra/backends/factory.py:BackendFactory()
  - sources/infra/default_exception_specs.py:()
  - sources/infra/llm/strategies/backup_failover.py:BackupModelFailoverStrategy()
  - sources/infra/deepagent/spec.py:DeepWorkerSpec()
confidence: medium
status: active
---

# infra 依赖关系

> `infra` 以 LangChain/DeepAgents 生态为核心栈：外部依赖集中在「模型调用 / 后端与沙箱 / MCP / 向量库」四类；仓内依赖呈「门面 `__init__` ← 各子包 ← 共用协议包」的稳定分层。全景见 [[repos/infra/overview]]、[[repos/infra/architecture]]。

## 对外部库依赖

| 外部库 | 使用位置 | 依赖符号/用途 | 耦合性质 | 风险与说明 |
|---|---|---|---|---|
| `langchain_core` | `deepagent/spec.py`、`mcp/tool_provider.py`、`llm/adapters.py`、`observability/core.py` | `BaseChatModel`、`BaseTool`、`Runnable`、`tools` | 强（核心抽象） | 是全部 LLM/工具/Trace 的类型基座，升级需同步 `langchain_mcp_adapters` |
| `deepagents` | `backends/factory.py`、`backends/encoding_fallback.py` | `StateBackend`、`backends.protocol.GrepMatch`/`ReadResult` | 强（后端契约） | 后端三态实现直接继承其协议；`encoding_fallback` 依赖其协议类型 |
| `langchain_mcp_adapters` | `mcp/client_manager.py`（`from langchain_mcp_adapters.client import MultiServerMCPClient`，导入处为受保护/条件导入） | `MultiServerMCPClient` | 中（可选能力） | 缺失时 MCP 能力不可用，需保证降级路径；配置由 `_build_client_config` 生成 |
| `qdrant_client` | `vector/qdrant_store.py` | `QdrantClient`、`qdrant_client.models` | 中（可选后端） | 仅向量检索路径需要；与 `vector/local_embedder` 组合可旁路外部嵌入 |
| `httpx` | `default_exception_specs.py`、`llm/strategies/backup_failover.py` | `TimeoutException`、`ConnectError` | 弱（异常分类） | 用于把网络超时/连接错误映射为可重试语义 |
| `openai` | `default_exception_specs.py`、`llm/strategies/backup_failover.py`、`llm/strategies/gateway_400_retry.py` | `APITimeoutError`、`APIConnectionError`、`InternalServerError`、`RateLimitError`、`BadRequestError` | 弱-中（异常语义） | 与 OpenAI 兼容网关（如自建 gateway）强相关，接入非 OpenAI 协议模型时需扩展异常规格 |
| `pydantic` | `deepagent/spec.py`（`BaseModel`/`ConfigDict`/`Field`） | 不可变配置模型 | 强（配置契约） | `frozen=True` 保证 spec 不可变，改配置须重建实例 |
| `protocols`（内部共享协议包，仓外） | `observability/core.py`（`protocols.evaluation.QualityEvaluatorProtocol`） | 评估协议 | 中（跨包契约） | 属跨仓共享契约，变更需双侧联调 |
| 标准库 | 全仓 | `asyncio`、`fnmatch`、`importlib`、`pkgutil`、`inspect`、`logging`、`pathlib`、`dataclasses` | 强 | 插件自发现基于 `pkgutil`+`importlib`，包结构即契约 |

## 仓内跨子模块依赖（方向：上层 → 下层）

| 消费者 | 被依赖模块/符号 | 依赖类型 | 说明 |
|---|---|---|---|
| `infra/__init__.py`（公共门面） | `observability`、`llm`、`exceptions`、`backends`、`deepagent`、`skills`、`mcp` | 聚合再导出 | 门面唯一聚合点，25 项 `__all__`；导入即设 `PYTHONUTF8=1` |
| `backends/factory.py` | `deepagents.backends.StateBackend`、`backends/permissions.WorkspacePathGuard`、`filesystem`、`sandbox`、`encoding_fallback` | 组合 + 分支装配 | 按 `BackendProfile` 三态选择实现；`wiki_restricted` 内建 debug 可写/gold+release 只读 |
| `backends/filesystem.py`、`backends/sandbox.py` | `backends/permissions.py`（路径守卫、`DEFAULT_DENIED_PATTERNS`） | 强制前置校验 | 所有读写/执行先过守卫，越界抛异常而非静默 |
| `deepagent/spec.py` | `backends`（`BackendProfile`、`PathAccessRule`）、`langchain_core` | 配置字段引用 + 类型提取 | `extract_chat_models` 剥壳取 `BaseChatModel`，保留旧 `backup_model` 兼容 |
| `deepagent/factory.py`、`deepagent/runner.py` | `deepagent/spec`、`llm/resilient_model`、`tools/registry`、`skills/skill_loader`、`mcp/tool_provider`、`deepagent/middlewares` | 组装 runtime | Runner 依赖工厂产物 + spec；工具/技能/MCP 均在 factory 阶段注入 |
| `deepagent/subagents.py` | `deepagent/spec`（`internal_subagents`）、`tools/registry` | 子智能体派生 | 子智能体以 spec 元组声明，递归受 `recursion_limit` 约束 |
| `mcp/tool_provider.py` | `tools/registry.ToolProviderProtocol`、`mcp/client_manager.McpClientManager` | 实现契约 + 调用客户端 | 实现 `get_tools_for_agent(agent_name) -> List[BaseTool]` 同构契约 |
| `tools/git_tools.py`、`tools/think_tools.py` | `tools/registry`、`observability` | 注册 + 观测 | 工具注册后由 catalog 统一装配，调用打点走 `log_execution`/`emit_component_status` |
| `skills/catalog_loader.py`、`skills/skill_loader.py` | `exceptions`（`AgentBusinessError` 派生）、`tools/registry` | 异常契约 + 工具挂载 | 解析失败/越权走统一异常族 |
| `observability/core.py`、`observability/legacy_context.py` | `protocols.evaluation`、插件包 `metrics`/`sinks` | 协议实现 + 插件自发现 | `MetricRegistry`/`SinkRegistry` 基于 `pkgutil` 扫描，新增插件无需改核心 |
| `llm/adapters.py`、`llm/resilient_model.py`、`llm/registry.py` | `llm/protocols`、`llm/strategies/*`、`default_exception_specs` | 协议 + 策略链 | 策略注册 → `build_pipeline` 装配；异常规格驱动重试/降级判定 |
| `vector/qdrant_store.py` | `protocols`（`VectorStoreProtocol`）、`qdrant_client` | 协议实现 | 与 `local_embedder` 组合成可替换检索栈 |
| `infra/exceptions.py` | 无仓内依赖 | 叶子模块 | `AgentBusinessError` 为 6 个公共异常的统一根 |

## 备注
- **循环依赖风险**：门面 `__init__` 聚合全部子包，子包内若反向 `import infra`（而非 `from infra.x import y`）将形成环；新增模块应使用绝对子模块路径导入。
- **可选依赖降级**：`langchain_mcp_adapters`、`qdrant_client` 属能力型依赖，缺失时应保持「导入不炸、调用报错」；条件导入已体现该意图，扩展时需沿用。
- **升级联动**：`langchain_core` / `deepagents` / `langchain_mcp_adapters` 三者版本需成组验证，`BaseTool`、`StateBackend`、MCP client 契约均为跨库共享面。
