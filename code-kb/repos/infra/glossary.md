---
title: infra 术语表
type: glossary
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/__init__.py
  - infra/backends/__init__.py
  - infra/deepagent/__init__.py
  - infra/llm/__init__.py
  - infra/tools/__init__.py
  - infra/mcp/__init__.py
  - infra/skills/__init__.py
  - infra/observability/__init__.py
  - infra/README.md
confidence: medium
status: active
---

# infra 术语表 (Glossary)

> 收集 `infra` 基础设施包的核心术语，每条给出一句话定义与所在文件，便于阅读 [[repos/infra/overview]] 与其他页面时对齐语义。

## 运行时与配置

| 术语 | 一句话定义 | 所在文件 |
|---|---|---|
| **DeepWorkerSpec** | 不可变（frozen）Pydantic 配置规范，声明 worker 名称、系统提示词、backend profile、工作区根目录、允许路径白名单、Shell 开关与超时、技能目录、递归限制及内层滑动窗口策略。 | `infra/deepagent/spec.py` |
| **DeepAgentRuntimeFactory** | 静态工厂，聚合受控后端、过滤保留名冲突工具、解析技能目录后调用 `create_deep_agent()` 编译 LangGraph 图实例。 | `infra/deepagent/factory.py` |
| **DeepAgentWorkerRunner** | 面向平台 AgentPlugin 的执行器包装：同步构造、首次调用异步懒加载编译图并缓存，负责上下文构建与结构化轨迹提取。 | `infra/deepagent/runner.py` |
| **BackendProfile** | 后端档位标识，控制文件系统与执行面暴露程度，当前支持 `ephemeral`、`wiki_restricted`（三阶段只读保护）、`local_sandbox` 三种。 | `infra/backends/factory.py` |
| **BackendFactory** | 按 `BackendProfile` 与工作区参数创建受控后端的工厂入口。 | `infra/backends/factory.py` |

## 安全与控制

| 术语 | 一句话定义 | 所在文件 |
|---|---|---|
| **Guard（WorkspacePathGuard）** | 工作区路径安全守卫，做 `allowed_roots` 白名单、敏感文件黑名单、声明式 `PathAccessRule` 三重校验。 | `infra/backends/permissions.py` |
| **GuardedFilesystemBackend** | 全量覆盖 `BackendProtocol` 同步/异步方法的受控文件系统后端，兼容 Win32 扩展路径并将越权/IO 异常转为结构化错误交回 LLM 自纠。 | `infra/backends/filesystem.py` |
| **GuardedLocalSandboxBackend** | 实现 `SandboxBackendProtocol` 的本地沙箱后端，含 bash 查找、UTF-8 代码页切换、超时熔断、输出截断与反退化护栏。 | `infra/backends/sandbox.py` |
| **Middleware（中间件）** | 单一职责、正交可组装的 `AgentMiddleware` 组件（守卫/遥测/滑动窗口/入参纠偏/模型灾备），主智能体与子智能体同构挂载。 | `infra/middlewares/*.py` |

## 扩展点

| 术语 | 一句话定义 | 所在文件 |
|---|---|---|
| **ToolProvider** | 工具提供者约定（`ToolProviderProtocol` + `ToolProviderSpec`），用 `@register_provider(priority=...)` 自注册，如 `GitToolProvider`。 | `infra/tools/registry.py`、`infra/tools/git_tools.py` |
| **ToolProviderCatalog / AggregatedToolRegistry** | 工具自发现目录与聚合注册器，启动时递归扫描 Provider 并按 `inspect.signature` 注入依赖后聚合出工具集。 | `infra/tools/registry.py` |
| **Skill（SkillCatalog）** | 技能目录加载器，扫描 `*/SKILL.md` 解析 Frontmatter，并按 `global`/`agents` 权限隔离控制可见性。 | `infra/skills/catalog_loader.py` |
| **DeepAgentSkillLoader** | 将 `SkillCatalog` 的权限结果桥接为 DeepAgents 原生 `SkillsMiddleware` 的虚拟路径技能列表。 | `infra/skills/skill_loader.py` |
| **MCP（McpClientManager）** | 多传输协议（stdio/sse/streamable_http）MCP 客户端连接池管理器，单服务失败降级跳过。 | `infra/mcp/client_manager.py` |
| **McpToolProvider** | 把远程 MCP 工具聚合为 Provider 并自注册进目录。 | `infra/mcp/tool_provider.py` |

## 容错与观测

| 术语 | 一句话定义 | 所在文件 |
|---|---|---|
| **ResilientModel（ResilientChatModel）** | 底层统一容灾包装，集中承载网关瞬态 400 原地重发一次与主备模型透明切换，使主/子智能体零重复容灾代码。 | `infra/llm/resilient_model.py` |
| **ModelRecoveryRegistry** | 模型恢复策略注册表，按 `DEFAULT_MODEL_RECOVERY_ORDER` 顺序编排 L1 JSON 修复、瞬态重试、备用模型切换等策略。 | `infra/llm/registry.py` |
| **FailureContext** | 异常标准化后的结构化失败上下文（由 `RegistryExceptionMapper` 产出），最终被封装为 `DeepAgentExecutionError` 上抛。 | `infra/registry_exception_mapper.py` |
| **Registry（多义）** | 泛指注册表：`ToolProviderCatalog`（工具）、`ModelRecoveryRegistry`（模型策略）、`SinkRegistry`/`MetricRegistry`（观测）。 | 见各所属文件 |
| **AgentBusinessError** | 统一业务异常基类，下派 `LowConfidenceIntentError`、`StructuredOutputError`、`KnowledgePipelineError`、`ModelServiceUnavailableError`、`SkillAccessDeniedError`。 | `infra/exceptions.py` |
