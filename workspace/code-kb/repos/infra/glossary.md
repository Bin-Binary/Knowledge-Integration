---
title: infra 基础设施层术语表
type: glossary
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - README.md:核心模块解析
  - SPEC.md:§3 核心模块详细规范
  - deepagent/spec.py:ResilientChatModel()
  - backends/permissions.py:WorkspacePathGuard()
  - exceptions.py:AgentBusinessError()
  - default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
confidence: medium
status: active
---

# 术语表 (Glossary)

> 本文件记录 `infra` 基础设施包中的核心术语，来源为 `README.md`、`SPEC.md` 与所在源码文件。
> 中文全称为代码中无直接来源的语义翻译（标注「(低置信度)」），英文名以代码标识符为准，未编造。
> 架构全景见 [[repos/infra/overview]]。

## 业务术语 (Business Terms)

| 缩略 | 英语全称 | 中文全称 | 使用场景 | 定义与来源 |
|------|----------|----------|----------|-----------|
| DeepWorkerSpec | Deep Worker Specification | 深度执行器规范 (低置信度) | 声明式定义一个 worker 的全部运行参数 | `frozen=True` 不可变 Pydantic 模型，声明 worker 名、系统提示词、后端 profile、工作区根、白名单、Shell 开关与超时、技能目录、内部子智能体、递归限制与滑动窗口策略（`deepagent/spec.py`） |
| BackendProfile | Backend Profile | 后端档位 (低置信度) | 选择文件系统/执行后端形态 | 字面量档位：`ephemeral`（纯内存零副作用）、`wiki_restricted`（三阶段只读保护）、`local_sandbox`（受控沙箱）；SPEC 另列演进档 `composite`（多挂载点） |
| FailureContext | Failure Context | 失败上下文 (低置信度) | 异常向上抛出前的标准化载荷 | `RegistryExceptionMapper.__call__(exc, trace_id=..., failed_stage=...)` 生成的不可变失败上下文，被包装进 `DeepAgentExecutionError`（`registry_exception_mapper.py`、`SPEC.md §3.2`） |
| AgentStep | Agent Step | 智能体步骤轨迹 (低置信度) | 从最终状态提取结构化执行轨迹 | runner 从 LangGraph 最终状态消息列表提取的单步结构化记录，与最终文本答复一起封装为 `AgentResponse` |
| RouteContext | Route Context | 路由上下文 (低置信度) | 上层平台把请求交给 worker 的入参 | 平台 AgentPlugin 的请求上下文，`DeepAgentWorkerRunner` 自动转换为输入消息 |
| internal_subagents | Internal Subagents | 内部子智能体 (低置信度) | 上下文隔离并行深挖源码 | `DeepWorkerSpec` 演进字段，主 Worker 通过原生 `task()` 并行派发隔离上下文子智能体，主上下文只收结构化摘要（`SPEC.md §3.3`） |
| memory_files | Memory Files | 运行经验记忆文件 (低置信度) | 跨会话沉淀工具链偏好 | 挂载持久化 `BaseStore` 与 `/memories/AGENTS.md`，与领域知识库 L1~L4 严格分工 |
| three-stage wiki | debug → gold → release | 三阶段知识治理 (低置信度) | 知识库目录读写权限分层 | `WIKI_THREE_STAGE_RULES`：`/debug/**` 可读写编辑，`/gold/**` 与 `/release/**` 强制只读 |

## 技术术语 (Engineering Terms)

| 缩略 | 英语全称 | 中文全称 | 使用场景 | 定义与来源 |
|------|----------|----------|----------|-----------|
| ResilientChatModel | Resilient Chat Model | 弹性聊天模型 (低置信度) | 全链路最底层的容灾出口 | 把主/备 `BaseChatModel` 统一封装，集中承载网关瞬态 400 JSON 抽风原地重发 1 次与主备透明容灾，使主智能体与所有并发子智能体零重复容灾代码（`deepagent/spec.py`） |
| WorkspacePathGuard | Workspace Path Guard | 工作区路径安全守卫 (低置信度) | 任何文件访问前的准入判定 | 三重校验：`allowed_roots` 白名单 + 全局敏感文件黑名单（`.env`、`*.pem`、`*.key`、`.git/**`）+ 自定义声明式 `PathAccessRule`（`backends/permissions.py`） |
| PathAccessRule | Path Access Rule | 路径访问规则 (低置信度) | 追加自定义路径权限 | 声明式规则对象，经 `DeepWorkerSpec.extra_path_rules` 注入，被 `WorkspacePathGuard` 消费 |
| ToolProviderCatalog | Tool Provider Catalog | 工具提供者目录 | 工具源的自发现注册中心 | 基于 `@register_provider(priority=...)` 的注册表，启动期自动收集 Provider，新增工具源无需改注册中心（`tools/registry.py`） |
| AggregatedToolRegistry | Aggregated Tool Registry | 聚合工具注册器 | 按智能体装配工具集 | `build_from_catalog()` 触发包递归扫描，基于 `inspect.signature` 做反射依赖注入，`get_tools_for_agent(agent_name=...)` 输出工具 |
| BackendFactory | Backend Factory | 后端工厂 | 由 profile 创建受控后端 | `BackendFactory.create(profile=..., workspace_root=..., allowed_roots=..., enable_shell=...)`（`backends/factory.py`） |
| GuardedFilesystemBackend | Guarded Filesystem Backend | 受控文件系统后端 (低置信度) | 只读/半写场景的文件访问 | 全量覆盖 `BackendProtocol` 同步与异步方法（`ls_info`/`read`/`write`/`edit`/`grep_raw`/`glob_info`/`upload_files`/`download_files` 及其 `a*` 变体），内置 Win32 扩展前缀剥离与 GBK 降级读取 |
| GuardedLocalSandboxBackend | Guarded Local Sandbox Backend | 受控本地沙箱后端 (低置信度) | 需要 Shell 执行的场景 | 实现 `SandboxBackendProtocol`：bash 探测、`chcp 65001`、`stdin=DEVNULL`、超时熔断、输出截断、反退化护栏 |
| anti-degradation guard | Anti-Degradation Guardrail | 反退化护栏 (低置信度) | 防止借执行器绕过编辑纪律 | 拦截超长命令夹带 `python -c open()` / `Set-Content` 等写文件行为，返回 `[TOOL_POLICY]` 错误 |
| DeepAgentRuntimeFactory | Deep Agent Runtime Factory | DeepAgent 运行时工厂 (低置信度) | 编译期装配图实例 | `build_worker()` 聚合后端、过滤与原生保留名冲突的工具、解析技能目录、装配主/子智能体后调用 `create_deep_agent()` |
| DeepAgentWorkerRunner | Deep Agent Worker Runner | DeepAgent 执行器包装 (低置信度) | 平台侧一次深度执行调用 | 同步 `__init__` 实例化，首次调用异步懒加载编译图并缓存复用，输出 `AgentStep` + 文本答复 |
| DeepAgentGuardMiddleware | Deep Agent Guard Middleware | 安全与异常边界中间件 (低置信度) | 每轮 agent / model / tool 调用前后 | `abefore_agent` 清洗最新用户消息；`awrap_model_call`、`awrap_tool_call` 统一异常边界，`GraphInterrupt`/`Interrupt` 严格透传 |
| DeepAgentContextWindowMiddleware | Deep Agent Context Window Middleware | 上下文窗口中间件 (低置信度) | 长任务轨迹治理 | 滑动窗口折叠（保留初始指令 + 最近 `keep_recent` 条）+ 伪终止自动续推 |
| DeepAgentToolSanitizerMiddleware | Deep Agent Tool Sanitizer Middleware | 工具入参归一化中间件 (低置信度) | 工具参数纠偏 | 物理绝对路径/误加工作区名 → 标准虚拟根路径；剥离沙箱 `execute` 不支持的 per-command `timeout` |
| DeepAgentTelemetryMiddleware | Deep Agent Telemetry Middleware | 遥测中间件 (低置信度) | 主/子智能体轮次观测 | 记录推理轮次心跳与工具入参摘要/耗时/结果预览 |
| ModelFailoverMiddleware | Model Failover Middleware | 模型灾备切换中间件 (低置信度) | 主模型失败时的兜底 | 主模型失败路由备用模型；内置 `is_transient_gateway_bad_request` 判定网关瞬态 400 |
| LocalJsonHealerMiddleware | Local JSON Healer Middleware | 本地 JSON 修复中间件 (低置信度) | 零延迟格式自愈 | L1 清洗（剥离 Markdown 标记、提取 JSON 候选），成功透明返回，失败原样抛出 |
| AgentBusinessError | Agent Business Error | 业务异常基类 (低置信度) | 所有预期业务异常的根 | 携带 `error_code`/`raw_output`/`user_friendly_hint`/`metadata`，天然满足 `ClassifiableErrorProtocol`（`exceptions.py`） |
| ClassifiableErrorProtocol | Classifiable Error Protocol | 可分类错误协议 (低置信度) | 异常映射引擎的鸭子类型契约 | 要求 `error_code`、`user_friendly_hint`、`to_failure_metadata()` 三项成员，无需显式继承 |
| DeepAgentExecutionError | Deep Agent Execution Error | DeepAgent 执行异常 (低置信度) | 抛出给主图 `recovery_node` | 由 `map_deepagent_exception` 生成，继承 `AgentBusinessError`，携带 `FailureContext` |
| RegistryExceptionMapper | Registry Exception Mapper | 声明式异常映射引擎 (低置信度) | 任意异常 → 标准错误码 | 支持自描述协议直通、`ExceptionMappingSpec` 批量注册、自定义规则函数，内置异常链遍历与敏感信息脱敏 |
| ExceptionMappingSpec | Exception Mapping Spec | 异常映射规则条目 (低置信度) | 定义一条匹配规则 | 由 `exc_types`、`error_code`、`message_template`、`user_friendly_hint`、`static_metadata`/`metadata_extractor`/`formatter` 组成；默认表见 `default_exception_specs.py` |
| SkillCatalog | Skill Catalog | 技能目录 | 技能可见性与权限隔离 | 解析 `integration.json`，扫描 `*/SKILL.md` 并解析 YAML Frontmatter，按 `global`/`agents` 权限控制可见性，支持 `*` 通配 |
| DeepAgentSkillLoader | Deep Agent Skill Loader | 技能加载适配器 (低置信度) | 对接 DeepAgents 渐进式披露 | 复用 `list_skills_for_agent()` 结果，输出去重技能目录给 `create_deep_agent(skills=...)` |
| McpClientManager | MCP Client Manager | MCP 连接池管理器 | 外部 MCP 服务接入 | 适配 `langchain-mcp-adapters`，支持 stdio/sse/streamable_http，单服务失败降级跳过 |
| emit_component_status | Emit Component Status | 组件状态发射器 | SSE 实时遥测 | 基于 `contextvars` 的协程安全遥测发射器（`observability.py`） |
| TwoStageQualityEvaluator | Two Stage Quality Evaluator | 两级质量评估器 (低置信度) | 信息质量把关 | L1 零 Token 前置快筛 + L2 异步语义深度评分，支持链式规则与分值钳制 |
