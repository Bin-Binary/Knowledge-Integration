---
title: infra 对外接口
type: api-surface
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/__init__.py
  - sources/infra/SPEC.md
  - sources/infra/exceptions.py:AgentBusinessError
  - sources/infra/backends/factory.py:BackendFactory
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/deepagent/factory.py:extract_chat_models
  - sources/infra/mcp/client_manager.py:McpClientManager
  - sources/infra/skills/catalog_loader.py:SkillCatalog
confidence: high
status: active
---

# infra 对外接口

> 本仓**不暴露 HTTP/RPC/MQ 接口**，对外接口面 = 包级 Python SDK（`infra/__init__.py` 的 22 个 `__all__` 导出）+ 3 个约定式扩展点（工具 Provider、技能目录、MCP 连接）。上层（`app/container.py`、`components/agents/tool_agents.py`）只允许经此面依赖 `infra`，符合 SPEC §1.1 的依赖倒置要求。

## 结论先行

1. `infra` 是**库型仓储**，接口面收敛为 `infra/__init__.py:__all__` 的 **22 个符号**，分 6 组：观测 5 / 模型适配 2 / 异常 6 / 后端与运行时 9 / 技能 2 / MCP 1（含重叠计）。
2. **真正的门面只有 2 个**：`DeepAgentWorkerRunner`（执行）与 `BackendFactory`（能力装配）；其余多为类型契约（`DeepWorkerSpec`、`BackendProfile`）与守卫件（`WorkspacePathGuard`）。
3. **反向依赖禁令是硬契约**：`infra` 不得 import `components/` `graphs/` `app/`（SPEC §6.1 验收项），因此本仓的「出参」不会出现上层类型。

## 对外接口

### A. 执行门面（主要用途）

| 接口/路由 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `DeepAgentWorkerRunner` | Python 同步/异步类 | `DeepWorkerSpec` | 图执行结果（消息 / 结构化输出） | `[[repos/infra/data-models]]` §DeepWorkerSpec | 唯一执行主干；首次调用懒编译并缓存 |
| `DeepAgentRuntimeFactory` | Python 类 | `DeepWorkerSpec` + 后端子组件 | 已装配的 DeepAgent 图 | `[[repos/infra/usecases/装配并执行受控子智能体]]` | 调 `create_deep_agent`，做工具去重与中间件挂载 |
| `extract_chat_models` | Python 函数 | `llm_client`（可能是中间件洋葱壳） | `(primary_model, backup_model)` | `[[repos/infra/usecases/编排中间件洋葱链]]` | 无损解包主备 `BaseChatModel`，使 `app/llm_factory.py` 无需改动 |

### B. 后端与安全守卫

| 接口/路由 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `BackendFactory` | Python 类 | `BackendProfile` + `workspace_root` + `allowed_roots` 等 | DeepAgents `BackendProtocol` 实例 | `[[repos/infra/usecases/受控文件与Shell命令执行]]` | 4 档路由：`ephemeral`/`wiki_restricted`/`local_sandbox`/`composite` |
| `BackendProfile` | 类型别名 | — | 字符串枚举 | `[[repos/infra/data-models]]` | 配置面标识，非运行时对象 |
| `WorkspacePathGuard` | Python 类 | `allowed_roots` + `rules` + `denied_patterns` | `resolve_and_validate()` → `Path` 或 `PermissionError` | `[[repos/infra/data-models]]` §PathAccessRule | 三重校验：白名单 → 敏感黑名单 → 自定义 deny 规则 |
| `GuardedFilesystemBackend` | Python 类 | 原生 `FilesystemBackend` 参数 + 守卫 | 受守卫的文件系统后端 | `[[repos/infra/submodules/技能目录加载与桥接/overview]]` | 写入/编辑前过 `WorkspacePathGuard` |
| `GuardedLocalSandboxBackend` | Python 类 | 沙箱参数 + 守卫 | 受守卫的沙箱后端（含 `execute`） | `[[repos/infra/usecases/受控文件与Shell命令执行]]` | 跨平台 Bash 探测、超时熔断、输出截断、反退化拦截 |

### C. 观测与遥测

| 接口/路由 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `bind_observability_context` | Python 函数 | trace 上下文（trace_id 等） | 绑定句柄（供 reset） | `[[repos/infra/usecases/遥测采集与事件总线发布]]` | 基于 `contextvars`，协程安全 |
| `reset_observability_context` | Python 函数 | 绑定句柄 | `None` | 同上 | 与 bind 成对使用，防上下文泄漏 |
| `setup_global_observability_logging` | Python 函数 | 日志配置 | `None` | 同上 | 全局日志初始化 + 脱敏注入 |
| `log_execution` | Python 装饰器 | 被装饰函数 | 原函数包装 | 同上 | 统一函数级埋点 |
| `emit_component_status` | Python 函数 | 组件名 + 状态 + 明细 | `None`（副作用：推送 SSE 队列） | `[[repos/infra/submodules/可观测性基础设施/overview]]` | 中间件在工具调用前后触发 |

### D. 模型适配与异常

| 接口/路由 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `LangChainStructuredAdapter` | Python 类 | `BaseChatModel` + 目标 schema | 结构化对象 | `[[repos/infra/usecases/结构化输出容错与输入清洗]]` | 失败抛 `StructuredOutputError` |
| `HybridLangChainAdapter` | Python 类 | `BaseChatModel` | 适配器实例 | `[[repos/infra/usecases/编排中间件洋葱链]]` | 洋葱链最内层落点 |
| `AgentBusinessError` | 异常基类 | `message` + `error_code` + `raw_output` + `user_friendly_hint` + `metadata` | 异常实例 | `[[repos/infra/data-models]]` | 天然满足 `ClassifiableErrorProtocol` |
| `LowConfidenceIntentError` | 异常子类 | `intent` + `confidence` | 错误码 `intent.low_confidence` | `[[repos/infra/usecases/统一异常捕获与映射]]` | 触发澄清反问恢复 |
| `StructuredOutputError` | 异常子类 | `message` + `raw_output` + `schema_name` | 错误码 `output.format_error` | 同上 | 解析/Pydantic 校验失败统一出口 |
| `ModelServiceUnavailableError` | 异常子类 | `message` + `status_code` + `is_rate_limit` | 错误码 `model.rate_limited` / `model.unavailable` | `[[repos/infra/usecases/模型实例化与灾备切换]]` | 429/502/503/504 防腐层统一异常 |
| `KnowledgePipelineError` | 异常子类 | `message` + `stage` | 动态码 `knowledge.{stage}_error` | `[[repos/infra/usecases/统一异常捕获与映射]]` | 知识采集/组织/检索环节 |
| `SkillAccessDeniedError` | 异常子类 | `agent_name` + `skill_name` | 错误码 `integration.skill_access_denied` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` | 技能越权 |

### E. 扩展点（约定式接口，非 `__all__` 函数）

| 接口/路由 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `ToolProvider` 实现 | Python 协议 | — | `name` / `priority` / `get_tools()` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` | 本仓约定 priority：领域工具 20、MCP 30；工具名不得与原生保留工具重名 |
| `SkillCatalog` | Python 类 | 技能根目录 + 权限上下文 | 过滤后的技能目录列表 | `[[repos/infra/submodules/技能目录加载与桥接/overview]]` | 权限隔离核心 |
| `DeepAgentSkillLoader` | Python 类 | `SkillCatalog` | `create_deep_agent(skills=...)` 所需目录列表 | 同上 | 交给原生 `SkillsMiddleware` 按需加载 `SKILL.md` |
| `McpClientManager` | Python 类 | server 配置（`stdio`/`sse`/`streamable_http`） | `BaseTool` 列表 / 连接池 | `[[repos/infra/submodules/MCP连接池/overview]]` | 单点降级，不因单 server 挂掉拖垮整体 |

## 版本、依赖与约束（备注）

- **最小框架版本**：`deepagents >= 0.7.0`（SPEC §1.2 明确写入职责矩阵）。
- **上下文注入契约**：`app/container.py` 需注入 `exception_mapper` 与 `workspace_root` 至 `shared_deps`；缺失会导致异常归一与路径守卫降级为默认值。
- **幂等与缓存**：`DeepAgentWorkerRunner` 首调用编译后缓存图实例，重复构造同 `DeepWorkerSpec` 不重复编译（低置信，未逐行核实缓存键）。
- **鉴权/限流**：仓内无鉴权与限流实现；限流语义通过 `ModelServiceUnavailableError(is_rate_limit=True)` **向上表达**，不在本仓落地。
- **无网络暴露面**：`infra` 不含任何 route/middleware 注册代码，不做 CORS、不做反向代理。

## 低置信点 / 待核

- **[标签:模糊待澄清]** `GuardedFilesystemBackend` / `GuardedLocalSandboxBackend` 的具体构造签名未逐行确认，上表入参列按 SPEC §3.1 与 `backends/` 导入推断。
- **[标签:需进一步拆解]** `extract_chat_models` 的返回是否恒为二元组（主 + 备）未确认；若无备用模型，第二项是 `None` 还是与主模型相同，需核对 `deepagent/factory.py` 实现。
- **[标签:模糊待澄清]** 22 个 `__all__` 中未导出 `vector/` 与 `tools/` 的任何符号，说明这两块目前**仅经工厂间接使用**，非公开 SDK 面；若需直连须自行 import 子模块（且 `vector/__init__.py` 存在性存疑）。

## 相关页面

- 上级总览：`[[repos/infra/overview]]`、`[[repos/infra/architecture]]`
- 术语：`[[repos/infra/glossary]]`；外部依赖：`[[repos/infra/api-depend]]`；数据结构：`[[repos/infra/data-models]]`
- 场景：`[[repos/infra/usecases/装配并执行受控子智能体]]`、`[[repos/infra/usecases/受控文件与Shell命令执行]]`、`[[repos/infra/usecases/工具技能与MCP能力供给]]`、`[[repos/infra/usecases/遥测采集与事件总线发布]]`
