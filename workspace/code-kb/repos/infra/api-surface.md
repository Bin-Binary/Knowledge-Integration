---
title: infra 对外接口面
type: api-surface
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/__init__.py:__all__()
  - infra/observability/core.py:EvaluationObservabilityDecorator()
  - infra/tools/registry.py:ToolProviderCatalog.build_from_catalog()
  - infra/mcp/tool_provider.py:McpToolProvider.get_tools_for_agent()
  - infra/backends/factory.py:BackendFactory()
confidence: high
status: active
---

# infra 对外接口

> `infra` 是进程内 Python 基础设施库（无 HTTP/RPC 暴露），唯一公共门面为包根 `__init__.py` 的 `__all__`（25 项），其余能力通过子模块深层路径导入。相关背景见 [[repos/infra/overview]]、[[repos/infra/architecture]]。
> 「关联契约」列指向承载该契约的子模块接口页——契约的收发双端在这些页内给出。

## 公共门面：`__all__`（25 项，`from infra import X`）

| 接口/符号 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `bind_observability_context` | 函数 | 执行上下文（会话/组件标识） | 绑定句柄 | [[repos/infra/submodules/可观测性与向量存储/api-both]] | 绑定当前执行/观测上下文 |
| `reset_observability_context` | 函数 | 无 | None | 同上 | 清理上下文，防串场 |
| `setup_global_observability_logging` | 函数 | 日志配置参数 | None | 同上 | 全局日志/路由初始化 |
| `log_execution` | 装饰器 | 被装饰 callable | 包装后 callable | 同上 | 统一执行耗时与异常日志 |
| `emit_component_status` | 函数 | 组件名 + 状态 | None（旁路 sink） | 同上 | 上报组件健康/状态事件 |
| `LangChainStructuredAdapter` | 类（StructuredLLMProtocol） | BaseChatModel + 结构化 schema | 结构化结果 | [[repos/infra/submodules/llm容灾适配/api-both]] | 单模型结构化输出适配 |
| `HybridLangChainAdapter` | 类 | 主/备模型链路 | 结构化结果 | 同上 | 主备混合结构化适配 |
| `AgentBusinessError` | 异常基类 | message | — | [[repos/infra/submodules/异常映射与净化质量/api-both]] | 业务异常根，统一错误语义 |
| `LowConfidenceIntentError` | 异常 | 置信度信息 | — | 同上 | 意图置信度不足 |
| `StructuredOutputError` | 异常 | 原始输出 | — | 同上 | 结构化解析失败（修复后仍失败） |
| `KnowledgePipelineError` | 异常 | 阶段信息 | — | 同上 | 知识管线阶段失败 |
| `ModelServiceUnavailableError` | 异常 | 服务/重试信息 | — | 同上 | 模型服务不可用（可重试） |
| `SkillAccessDeniedError` | 异常 | skill + 原因 | — | [[repos/infra/submodules/工具与扩展接入/api-both]] | 技能读取越权/路径拒绝 |
| `BackendFactory` | 类（工厂） | profile + 路径规则 | 后端实例 | [[repos/infra/submodules/受控后端与沙箱/api-both]] | 按 profile 造 DeepAgents 后端 |
| `BackendProfile` | 类型别名 `Literal` | — | `ephemeral`/`wiki_restricted`/`local_sandbox` | 同上 | 后端形态枚举（契约级） |
| `GuardedFilesystemBackend` | 类 | 根目录 + 守卫规则 | 文件系统后端 | 同上 | 受守卫的文件读写后端 |
| `GuardedLocalSandboxBackend` | 类 | 沙箱根 + 超时 | 执行后端 | 同上 | 本地受控 shell 执行后端 |
| `WorkspacePathGuard` | 类 | allowed_roots + rules | 校验结果/异常 | 同上 | 路径越界与敏感文件拦截 |
| `DeepWorkerSpec` | 模型（pydantic，frozen） | 见 data-models | — | [[repos/infra/submodules/deepagent运行时/api-both]] | 单体 DeepAgent 节点不可变配置 |
| `DeepAgentWorkerRunner` | 类 | spec + 模型 | 执行结果 | 同上 | 工作节点执行器 |
| `DeepAgentRuntimeFactory` | 类（工厂） | spec + 依赖 | runtime/agent | 同上 | 组装 runtime（后端+工具+技能） |
| `extract_chat_models` | 函数 | llm client 对象 | `BaseChatModel` 元组 | [[repos/infra/submodules/llm容灾适配/api-both]] | 从兼容层剥出真实 chat model |
| `SkillCatalog` | 类（SkillCatalogProtocol） | 技能目录根 | 技能元数据集合 | [[repos/infra/submodules/工具与扩展接入/api-both]] | SKILL.md 目录解析与索引 |
| `DeepAgentSkillLoader` | 类 | catalog + 名称 | 技能加载结果 | 同上 | 技能装载到 agent |
| `McpClientManager` | 类 | 集成清单（IntegrationManifest） | MCP client 配置/客户端 | 同上 | 多 server MCP 客户端管理 |

## 仓内深层入口（子模块级，非门面导出）

| 接口/符号 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `infra.llm.protocols.StructuredLLMProtocol` / `ModelRecoveryContext` | Protocol / dataclass | scene、last_error、messages、kwargs | 恢复上下文 | [[repos/infra/submodules/llm容灾适配/data-models]] | 模型调用失败时的可变恢复上下文 |
| `infra.llm.resilient_model.ResilientChatModel` | 类（BaseChatModel） | 底层模型 + 策略链 | chat model | 同上 | 韧性模型（重试/降级/修复） |
| `infra.llm.registry.register` / `build_pipeline` | 类方法 | 策略注册、链路构建 | 策略管线 | 同上 | 模型策略注册表与管线装配 |
| `infra.llm.strategies.*`（`BackupModelFailoverStrategy`、`TransientGateway400RetryStrategy`、`Utf8ControlCharSanitizer`、`L1StructuredJsonHealer`） | 策略类 | 请求/响应 | 修复后请求/输出 | 同上 | 主备切换、网关 400 重试、输入净化、L1 JSON 修复 |
| `infra.default_exception_specs` | 模块常量表 | 异常类型 | 分类规格 | [[repos/infra/submodules/异常映射与净化质量/api-both]] | 超时/连接/openai 异常 → 统一分类 |
| `infra.tools.registry.ToolProviderProtocol` / `ToolProviderCatalog` | Protocol / 类 | provider 类注册、包名扫描 | `ToolProviderSpec` 列表 | [[repos/infra/submodules/工具与扩展接入/api-both]] | 工具提供者自发现目录 |
| `infra.tools.git_tools.*` / `infra.tools.think_tools.*` | 包内工具 | tool 调用参数 | 工具结果 | 同上 | Git 与思考类工具实现 |
| `infra.mcp.tool_provider.McpToolProvider.get_tools_for_agent` | 方法 | agent_name | `List[BaseTool]` | 同上 | MCP server 工具 → LangChain tool |
| `infra.mcp.client_manager.McpClientManager._build_client_config` | 方法 | manifest | server→client 配置 | 同上 | 由清单生成 `MultiServerMCPClient` 配置 |
| `infra.backends.encoding_fallback` | 模块（编码回退） | 写入内容 | `GrepMatch`/`ReadResult` | [[repos/infra/submodules/受控后端与沙箱/api-both]] | 非 UTF-8 场景读写回退 |
| `infra.observability.core.EvaluationObservabilityDecorator` | 类（装饰器） | evaluator + registries | 观测增强 evaluator | [[repos/infra/submodules/可观测性与向量存储/api-both]] | 评估过程指标/可视化注入 |
| `infra.observability.core.MetricRegistry` / `SinkRegistry` | 插件注册表 | 插件类 | 插件实例 | 同上 | 指标与 sink 的插件发现 |
| `infra.observability.metrics.shannon_entropy.ShannonEntropyMetric` | 指标插件 | 文本 | 熵值指标 | 同上 | 压缩/信息量度量样例 |
| `infra.observability.sinks.html_chart_sink.HtmlChartObservationSink` | sink 插件 | 观测记录 | HTML 图表文件 | 同上 | 可视化产物落地 |
| `infra.skills.catalog_loader.SkillCatalog` | 类 | 目录根 | 技能索引 | [[repos/infra/submodules/工具与扩展接入/api-both]] | 解析失败抛内部 `_SkillParseError`，越权抛 `_SkillAccessDeniedError` |
| `infra.vector.qdrant_store.QdrantVectorStore` | 类（VectorStoreProtocol） | collection/向量 | 检索结果 | [[repos/infra/submodules/可观测性与向量存储/api-both]] | Qdrant 适配实现 |
| `infra.vector.local_embedder` | 模块 | 文本 | 向量 | 同上 | 无外部依赖的本地嵌入 |
| `infra.deepagent.middlewares.*`（如 `ToolOutputTruncatorMiddleware`） | 中间件 | tool 输出 | 截断后输出 | [[repos/infra/submodules/deepagent运行时/api-both]] | 工具输出截断、压缩等横切能力 |

## 备注
- 包导入即执行 `os.environ.setdefault("PYTHONUTF8","1")`，宿主无需另行设置；属隐式副作用，集成时须知晓。
- 无网络路由，无鉴权/限流概念；安全边界由 `WorkspacePathGuard` + `BackendProfile` 在进程内实施。
- 版本兼容：`extract_chat_models` 保留旧式外层切面剥离逻辑（`backup_model` 兼容字段），说明存在历史包装层。
