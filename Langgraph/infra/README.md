# Infra 基础设施层

`infra` 是 LangGraph 应用的核心基础设施包，为上层业务与 Agent 提供开箱即用的底层能力支撑。它涵盖了 LLM 交互适配、DeepAgents 模块化运行时与受控后端、正交横切中间件、统一异常处理、可观测性、输入清洗、工具自发现与注册、技能与 MCP 扩展集成以及向量存储等关键领域，旨在通过标准化协议与声明式配置降低系统复杂度，提升鲁棒性与可维护性。

---

## 📁 目录结构

```text
infra/
├── __init__.py                      # 包门面入口，统一导出核心公共 API（纵向兼容隔离墙）
├── adapters.py                      # LLM 模型适配器（结构化输出 / 流式 / 工具调用）
├── deepagent_runtime.py             # 向后兼容重导出垫片（委派至 infra.deepagent）
├── default_exception_specs.py       # 声明式异常映射默认配置表
├── exceptions.py                    # 统一业务异常体系定义
├── observability.py                 # 可观测性基础设施（日志/追踪/遥测）
├── quality_evaluator.py             # 两级信息质量评估器
├── registry_exception_mapper.py     # 声明式异常标准化映射引擎
├── sanitization_pipeline.py         # 输入清洗与 JSON 容错修复管道
├── backends/
│   ├── __init__.py                  # 子包导出
│   ├── factory.py                   # DeepAgents 存储与执行后端工厂
│   ├── filesystem.py                # 受控文件系统后端（兼容 Win32 扩展路径与 UTF-8 容错解码）
│   ├── permissions.py               # 工作区路径安全守卫与声明式访问规则
│   └── sandbox.py                   # 受控本地沙箱后端与反退化护栏
├── deepagent/
│   ├── __init__.py                  # 子包门面导出
│   ├── spec.py                      # DeepWorkerSpec 不可变规范 & ResilientChatModel 统一容灾包装
│   ├── subagents.py                 # AGENTS.md 环境契约加载、共享中间件链构建与 Subagent 装配
│   ├── factory.py                   # DeepAgentRuntimeFactory（组装后端/工具/技能并编译图实例）
│   └── runner.py                    # DeepAgentWorkerRunner（懒加载图缓存、上下文构建、轨迹提取）
├── mcp/
│   ├── __init__.py                  # 子包导出
│   ├── client_manager.py            # MCP 客户端连接池管理器
│   └── tool_provider.py             # MCP 工具提供者（自注册到 ToolProviderCatalog）
├── middlewares/
│   ├── deepagent_bridge.py          # DeepAgents 护城河桥接中间件（主备容灾 / 遥测 / 异常映射）
│   ├── deepagent_context_window.py  # 内层执行级滑动窗口折叠 & 伪终止自动续推中间件
│   ├── deepagent_tool_sanitizer.py  # 工具入参归一化中间件（物理路径->虚拟路径 / 去重复前缀）
│   ├── local_json_healer.py         # 本地 JSON 格式修复中间件
│   └── model_failover.py            # 大模型灾备切换中间件
├── skills/
│   ├── __init__.py                  # 子包导出
│   ├── catalog_loader.py            # 外部技能目录加载器
│   └── skill_loader.py              # DeepAgents 技能目录适配器
├── tools/
│   ├── __init__.py                  # 子包导出
│   ├── git_tools.py                 # 受控全功能 Git 工具集
│   └── registry.py                  # 工具提供者自发现目录 & 聚合注册器
└── vector/
    ├── local_embedder.py            # 本地 sentence-transformers 向量化
    └── qdrant_store.py              # Qdrant 向量数据库适配器
```

---

## 🧩 核心模块解析

### 1. LLM 交互与正交中间件链

负责与底层大模型交互，并通过单一职责洋葱中间件提供容错、上下文治理与入参纠偏能力。

- **`adapters.py`**：提供 `LangChainStructuredAdapter`（纯结构化输出）与 `HybridLangChainAdapter`（流式+工具调用复合适配），封装 LangChain 原生接口，自动注入 JSON 提示词并提取诊断元数据。
- **`middlewares/model_failover.py`**：灾备切换中间件。主模型失败时自动路由至备用模型重跑；流式场景下仅在未吐出 Token 时切换以防乱码。定义 `DEFAULT_FAILOVER_EXCEPTIONS` 瞬态异常白名单（限流/超时/网关错误/解析失败等）。
- **`middlewares/local_json_healer.py`**：本地 JSON 修复中间件。拦截格式解析异常，零延迟执行 L1 级清洗（剥离 Markdown 标记、提取 JSON 候选），修复成功透明返回，失败则原样抛出。
- **`middlewares/deepagent_bridge.py`**：DeepAgents 护城河桥接中间件（`DeepAgentGuardMiddleware`），专职：① `abefore_agent` 清洗进入 Worker 的最新用户消息；② `awrap_model_call` 记录推理轮次心跳并在主模型异常时无缝切换 `backup_model`；③ `awrap_tool_call` 提取入参摘要/耗时/输出预览并实时推送遥测；④ 异常拦截边界经 `RegistryExceptionMapper` 标准化为 `FailureContext`。同时定义 `DeepAgentExecutionError` 与 `map_deepagent_exception()`。
- **`middlewares/deepagent_context_window.py`**：内层执行级上下文窗口中间件（`DeepAgentContextWindowMiddleware`），专职：① 单次长任务滑动窗口折叠（永久保留初始任务指令与最近 `keep_recent` 条轨迹，将中间早期长输出 `ToolMessage` 折叠为摘要）；② 伪终止自动续推（拦截模型因输出截断或仅输出过渡语而未发出 `tool_calls` 的假结束）。
- **`middlewares/deepagent_tool_sanitizer.py`**：工具入参自动修复中间件（`DeepAgentToolSanitizerMiddleware`），专职：① 将原生文件系统工具的物理绝对路径或误加工作区目录名（如 `/workspace/ds-build`）静默归一化为标准虚拟根路径（`/ds-build`）；② 剥离沙箱 `execute` 不支持的 per-command `timeout` 参数。

**调用链路**：
- 平台状态机场景：`ModelFailoverMiddleware` → `LocalJsonHealerMiddleware` → `Adapter`
- DeepAgents 运行时场景：`DeepAgentGuardMiddleware` → `DeepAgentContextWindowMiddleware` → `DeepAgentToolSanitizerMiddleware`

---

### 2. DeepAgents 模块化运行时与受控后端

将 DeepAgents 框架的 `create_deep_agent()` 编译能力封装为高内聚子包，并通过受控后端实现文件系统与 Shell 执行的安全隔离。

- **`deepagent/spec.py`**：
  - **`DeepWorkerSpec`**：不可变配置规范（frozen Pydantic model），声明 worker 名称、系统提示词、后端 profile、工作区根目录、允许路径白名单、额外路径规则、Shell 开关与超时、技能目录、内部子智能体配置、递归限制以及内层滑动窗口策略（`enable_in_task_compaction`、`in_task_keep_recent`）。
  - **`ResilientChatModel` & `extract_chat_models()`**：从中间件洋葱链剥离底层主、备 `BaseChatModel` 并统一封装为原生 `ResilientChatModel`，在最底层集中承载网关瞬态 400 JSON 抽风原地重发 1 次与主备模型透明容灾，使主智能体与所有并发子智能体零重复容灾代码。
- **`deepagent/subagents.py`**：
  - 负责编译期加载工作区根目录 `AGENTS.md` 公共环境契约并渲染动态变量（`{{WORKSPACE_ROOT}}`、`{{OS_NAME}}`）；为主智能体与所有内部子智能体（含显式声明的 `general-purpose`）构建同构的洋葱中间件链（守卫、独立前缀遥测、内层滑动窗口、路径归一化）并注入只读增强工具白名单。
- **`deepagent/factory.py`**：
  - **`DeepAgentRuntimeFactory`**：静态工厂，`build_worker()` 聚合后端、过滤冲突工具、解析技能目录，协同 `subagents.py` 装配主/子智能体后调用 `create_deep_agent()` 编译 LangGraph 图实例。

- **`deepagent/runner.py`**：
  - **`DeepAgentWorkerRunner`**：面向平台 AgentPlugin 的开箱即用执行器包装，支持同步 `__init__` 实例化（契合 `container.py` 装配流程），首次调用时异步懒加载编译图并缓存复用，自动将 `RouteContext` 转换为输入消息并从最终状态提取结构化 `AgentStep` 轨迹与文本答复。

- **`backends/factory.py`**：
  - **`BackendFactory`**：三种 profile 的后端工厂——`ephemeral`（纯内存 `StateBackend`，零宿主机副作用）；`wiki_restricted`（知识库三阶段目录受控后端，debug 可写、gold/release 强制只读）；`local_sandbox`（受控本地沙箱后端，解锁原生文件系统工具 + execute Shell 工具）。
  - **`GuardedFilesystemBackend`**：在 DeepAgents 原生 `FilesystemBackend` 外层叠加 `WorkspacePathGuard`，强制校验读写/编辑/列目录/检索的路径白名单与只读规则，越权时返回结构化错误信息让 LLM 自主纠偏。内置 `_strip_win_prefix` 与 `_resolve_path` 覆写，彻底兼容 Windows Win32 扩展长度前缀（`\\?\`）。
  - **`GuardedLocalSandboxBackend`**：继承 `GuardedFilesystemBackend` 并实现 `SandboxBackendProtocol`，提供 `execute`/`aexecute` 方法。内置跨平台 bash 动态查找（兼容 Git for Windows）、Windows UTF-8 代码页强制切换、`stdin=DEVNULL` 防挂起、超时熔断与输出截断、反退化护栏（拦截通过 Shell 拼接超长内联脚本写文件的行为）。

- **`backends/permissions.py`**：
  - **`WorkspacePathGuard`**：工作区路径安全守卫，三重校验：① `allowed_roots` 白名单（防路径穿越与符号链接逃逸）；② 全局敏感文件黑名单（`.env`/`*.pem`/`*.key`/`.git/**`）；③ 自定义声明式 `PathAccessRule`。
  - **`PathAccessRule`**：单条声明式文件系统路径访问规则（pattern + operations + mode + reason）。
  - **`WIKI_THREE_STAGE_RULES`**：专为知识闭环引擎定制的三阶段存储治理规则（`gold/**` 与 `release/**` 强制只读）。
  - **`DEFAULT_DENIED_PATTERNS`**：全局默认拦截的敏感路径/文件模式元组。

---

### 3. 统一异常体系与声明式映射

提供标准化的异常定义与自动映射机制，将底层杂乱异常转化为业务可处理的统一上下文。

- **`exceptions.py`**：定义 `AgentBusinessError` 基类及 5 大业务子类（意图置信度低、结构化输出错误、模型不可用、知识库异常、技能越权），天然满足 `ClassifiableErrorProtocol`。
- **`registry_exception_mapper.py`**：声明式异常映射引擎。支持自描述协议直通、声明式 Spec 批量注册与自定义规则函数，内置异常链遍历与敏感信息脱敏，输出标准化 `FailureContext`。
- **`default_exception_specs.py`**：预定义 6 条优先级映射规则，覆盖限流(429)、超时(504)、服务端错误(503)、输出截断、校验失败与格式错误。

---

### 4. 可观测性与输入管道

保障请求执行过程的可追踪性与输入数据的洁净度。

- **`observability.py`**：基于 `contextvars` 实现协程安全的 `trace_id`/`session_id`/`is_verbose`/`stream_queue` 绑定；提供日志过滤器自动注入上下文并对密钥/内网IP脱敏；内置 `log_execution` 同步/异步执行日志装饰器；提供 `emit_component_status` 实时遥测状态发射器。
- **`sanitization_pipeline.py`**：基于 Runnable 管道的输入清洗（移除控制字符/路径归一化/空白裁剪）与 `LenientJsonPayloadRepairer` 网关字节流 JSON 容错修复。

---

### 5. 工具自发现与注册体系

通过协议与装饰器实现工具提供者的解耦与自动聚合。

- **`tools/registry.py`**：核心注册中枢。`ToolProviderCatalog` 基于 `@register_provider` 装饰器实现全局自发现（递归扫描 `infra.tools`/`infra.skills`/`infra.mcp` 三个包）；`AggregatedToolRegistry` 负责按需依赖注入实例化，并按 `priority` 优先级为 Agent 聚合去重工具。
- **`tools/git_tools.py`**：`GitToolProvider`（priority=20），受控全功能 Git 工具集，提供 9 个 StructuredTool：`git__log`、`git__show_batch`、`git__status_diff`、`git__branch`、`git__checkout`、`git__clone`、`git__pull`、`git__add_commit`、`git__push`（默认需审批）。
- **`mcp/tool_provider.py`**：MCP 外部工具提供者（priority=30），将 `McpClientManager` 获取的工具适配为同构 Tool。

> **注意**：DeepAgents 原生文件系统工具（`ls`/`read_file`/`write_file`/`edit_file`/`glob`/`grep`/`execute`/`task`/`write_todos`）由框架自动挂载，受 `GuardedFilesystemBackend`/`GuardedLocalSandboxBackend` 与 `DeepAgentToolSanitizerMiddleware` 安全隔离，不通过 `ToolProviderCatalog` 注册。

---

### 6. 技能与 MCP 扩展

- **`skills/catalog_loader.py`**：`SkillCatalog`（实现 `SkillCatalogProtocol`）解析 `integration.json` 中的技能目录配置，遍历扫描 `*/SKILL.md` 并解析 YAML Frontmatter 提取 name 与 description，按 `global` 与 `agents` 权限隔离配置控制可见性，支持 `*` 通配符自动开放全部技能。
- **`skills/skill_loader.py`**：`DeepAgentSkillLoader` 桥接现有 `SkillCatalog` 权限配置与 DeepAgents 原生 `SkillsMiddleware`，复用 `list_skills_for_agent()` 权限隔离结果，提取并去重合法技能目录路径，支持转换为虚拟根路径格式（如 `/skills`）供 `create_deep_agent(skills=...)` 按需渐进式披露 `SKILL.md`。
- **`mcp/client_manager.py`**：适配 `langchain-mcp-adapters`，支持 stdio/sse/streamable_http 传输，按配置拉取工具列表并按权限过滤，单服务失败降级跳过。

---

### 7. 向量与质量评估

- **`vector/`**：提供 `LocalSentenceEmbedder`（基于 `BAAI/bge-small-zh-v1.5`）与 `QdrantVectorStore`（支持本地/远程模式、COSINE 距离、通用条件字典转 Filter）。
- **`quality_evaluator.py`**：`TwoStageQualityEvaluator` 实现 L1 零 Token 前置拦截快筛与 L2 异步语义深度评分，支持链式规则注册与分值钳制。

---

## 🏗️ 横向扩展与纵向兼容工程规范

### 一、 横向扩展机制（新增能力零侵入，遵循 OCP 开闭原则）

| 扩展维度 | 扩展机制 | 标准操作步骤 |
| :--- | :--- | :--- |
| **1. 新增工具源** | **自发现注册目录** (`@register_provider`) | 在 `infra/tools/` 或独立包下新建 Provider 类，标注 `@ToolProviderCatalog.register_provider(priority=...)`，启动时 `AggregatedToolRegistry` 自动扫描并通过 `inspect.signature` 注入依赖，无需修改注册中心代码。 |
| **2. 新增横切治理** | **正交中间件组装** (`AgentMiddleware`) | 在 `infra/middlewares/` 新建单一职责中间件（控制在 150 行内），在 `DeepAgentRuntimeFactory.build_worker` 的 `middlewares` 列表中按需挂载，不修改现有中间件。 |
| **3. 新增异常规则** | **声明式映射引擎** (`ExceptionMappingSpec`) | 在 `default_exception_specs.py` 追加一条声明式映射规则（异常类型 + 优先级 + 目标错误码），`RegistryExceptionMapper` 自动生效。 |
| **4. 新增外部技能** | **文件系统即插件** (`SKILL.md`) | 在工作区 `skills/<技能名>/` 下放置 `SKILL.md` 并在 `integration.json` 配置权限，`SkillCatalog` 与 `DeepAgentSkillLoader` 自动发现并按需渐进式披露。 |
| **5. 新增存储/模型后端** | **协议驱动适配** (`protocols/`) | 实现 `protocols/` 中对应的存储或模型协议（如新增 MilvusStore），在容器装配层替换注入即可，业务组件零感知。 |

### 二、 纵向兼容策略（底层升级与内部重构不破坏上层）

1. **包门面隔离墙（`infra/__init__.py`）**：
   - 上层业务（`components/`、`graphs/`、`app/`）统一从 `infra` 顶层导出导入公开类与函数（如 `from infra import DeepWorkerSpec, DeepAgentWorkerRunner`）。
   - 内部子包拆分时，通过更新 `infra/__init__.py` 的重导出路径，并保留旧文件名作为兼容垫片（`infra/deepagent_runtime.py`），确保存量调用方与单元测试零报错平滑过渡。
2. **不可变契约增量演进（`DeepWorkerSpec` 默认值原则）**：
   - 当运行时需要增加新特性（如 `enable_in_task_compaction: bool = True`、`in_task_keep_recent: int = 12`）时，严禁修改已有必填字段签名，一律在 `DeepWorkerSpec` 末尾追加带安全默认值的可选字段，所有已注册的 `AgentPlugin` 无需改动即可自动继承新能力。
3. **第三方框架防腐层（Anti-Corruption Layer）**：
   - 将 `deepagents` 和 `langchain` 的原生对象（`ModelRequest`、`ModelResponse`、`ToolCallRequest`、`AIMessage`）彻底隔离在 `infra/` 内部，通过 `extract_chat_models()`、`_extract_last_ai_message()` 等适配函数转换。
   - 跨出 `infra/` 边界的数据一律使用平台自有的不可变 Pydantic 模型（`RouteContext`、`AgentResponse`、`FailureContext`），确保底层框架升级时影响面严格锁定在 `infra/` 内部。

---

## 🚀 运行机制

### 启动阶段
1. `AggregatedToolRegistry.build_from_catalog()` 触发包递归扫描，所有 `@register_provider` 装饰的 Provider（`GitToolProvider` `priority=20`、`McpToolProvider` `priority=30`）自动注册，随后基于 `inspect.signature` 匹配依赖并实例化。
2. `DeepAgentRuntimeFactory.build_worker()` 根据 `DeepWorkerSpec` 调用 `BackendFactory.create()` 创建受控后端，聚合工具并过滤与 DeepAgents 原生保留名称冲突的工具，加载并渲染工作区 `AGENTS.md` 环境契约（同步注入主/子智能体），按洋葱顺序组装 `DeepAgentGuardMiddleware`、`DeepAgentContextWindowMiddleware` 与 `DeepAgentToolSanitizerMiddleware`，最终调用 `create_deep_agent()` 编译图实例。

### 请求阶段（`DeepAgentWorkerRunner.run`）
1. `extract_chat_models()` 从中间件洋葱链提取底层 `BaseChatModel`（仅在首次编译时执行一次并缓存）。
2. 绑定可观测性上下文（`trace_id` / `session_id` / `is_verbose` / `stream_queue`）。
3. `DeepAgentGuardMiddleware.abefore_agent` 清洗最新用户消息 → LLM 推理轮次经 `DeepAgentContextWindowMiddleware`（滑动窗口折叠与伪终止续推）与 `DeepAgentGuardMiddleware`（心跳监控与主备容灾） → 工具调用经 `DeepAgentToolSanitizerMiddleware`（路径归一化与参数纠偏）与 `DeepAgentGuardMiddleware`（遥测透传）。
4. 执行结果从最终状态消息列表中提取结构化 `AgentStep` 轨迹与最终文本答复，封装为标准 `AgentResponse`。

### 异常处理与请求结束
- **异常处理**：LLM/工具异常 → `DeepAgentGuardMiddleware` 拦截 → 主模型失败时切换 `backup_model` 重试 → 仍失败则经 `RegistryExceptionMapper` 匹配规则标准化为 `FailureContext` → 封装为 `DeepAgentExecutionError` 向上抛出 → 交由主图 `recovery_node` 降级。`GraphInterrupt` / `Interrupt` 等原生控制流异常严格透传，绝不吞没人工审批中断信号。
- **请求结束**：无损重置可观测性协程上下文。

---

## 📖 使用指南

### 基本引入

```python
from infra import (
    setup_global_observability_logging,
    bind_observability_context,
    reset_observability_context,
    emit_component_status,
    log_execution,
    LangChainStructuredAdapter,
    HybridLangChainAdapter,
    AgentBusinessError,
    StructuredOutputError,
    BackendFactory,
    BackendProfile,
    GuardedFilesystemBackend,
    GuardedLocalSandboxBackend,
    WorkspacePathGuard,
    DeepWorkerSpec,
    DeepAgentWorkerRunner,
    DeepAgentRuntimeFactory,
    extract_chat_models,
    SkillCatalog,
    DeepAgentSkillLoader,
    McpClientManager,
)
```

### 构建 DeepAgent Worker

```python
from infra import DeepWorkerSpec, DeepAgentWorkerRunner

spec = DeepWorkerSpec(
    worker_name="knowledge_worker",
    system_prompt="你是一个知识库整理助手...",
    backend_profile="local_sandbox",   # ephemeral / wiki_restricted / local_sandbox
    workspace_root="/data/workspace",
    allowed_roots=("/data/workspace",),
    enable_shell=True,
    shell_timeout_sec=60.0,
    skills_dirs=("/data/workspace/skills",),
    recursion_limit=80,
    enable_in_task_compaction=True,
    in_task_keep_recent=12,
)

runner = DeepAgentWorkerRunner(
    spec,
    llm_client=failover_middleware,     # 传入中间件洋葱链，内部自动提取 BaseChatModel
    tool_registry=tool_registry,        # 可选：AggregatedToolRegistry
    skill_catalog=skill_catalog,        # 可选：SkillCatalog
    exception_mapper=mapper,            # 可选：RegistryExceptionMapper
    sanitizer=sanitizer,                # 可选：InputSanitizationPipeline
)

# 首次调用异步懒加载编译图并缓存复用
response = await runner.run(route_context, thread_id="session-001")
```

### 创建受控后端

```python
from infra import BackendFactory

# 纯内存后端（零宿主机副作用）
ephemeral = BackendFactory.create(profile="ephemeral")

# 知识库三阶段受控后端（gold/release 只读）
wiki_backend = BackendFactory.create(
    profile="wiki_restricted",
    workspace_root="/data/llm_wiki",
)

# 本地沙箱后端（解锁文件系统工具 + Shell 执行）
sandbox_backend = BackendFactory.create(
    profile="local_sandbox",
    workspace_root="/data/workspace",
    allowed_roots=("/data/workspace", "/data/repos"),
    enable_shell=True,
    shell_timeout_sec=120.0,
)
```

### 初始化工具注册表

```python
from infra.tools.registry import AggregatedToolRegistry

tool_registry = AggregatedToolRegistry.build_from_catalog(
    allowed_roots=["/data/workspace"],
    allowed_agents=None,
)
tools = await tool_registry.get_tools_for_agent(agent_name="my_agent")
```

### 配置 LLM 调用链

```python
from infra.adapters import HybridLangChainAdapter
from infra.middlewares.model_failover import ModelFailoverMiddleware
from infra.middlewares.local_json_healer import LocalJsonHealerMiddleware

primary_adapter = HybridLangChainAdapter(primary_llm)
fallback_adapter = HybridLangChainAdapter(fallback_llm)
failover_middleware = ModelFailoverMiddleware(primary_adapter, fallback_adapter)
healer_middleware = LocalJsonHealerMiddleware(failover_middleware)
result = await healer_middleware.generate_with_tools(...)
```

### 统一异常捕获与映射

```python
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.default_exception_specs import DEFAULT_EXCEPTION_SPECS

mapper = RegistryExceptionMapper()
mapper.register_specs(DEFAULT_EXCEPTION_SPECS)
try:
    ...
except Exception as e:
    failure_context = mapper.map(e)
```

### 绑定可观测性上下文

```python
from infra.observability import bind_observability_context, reset_observability_context

async def handle_request(trace_id, session_id):
    tokens = bind_observability_context(
        trace_id=trace_id,
        session_id=session_id,
        is_verbose=True,
    )
    try:
        pass
    finally:
        reset_observability_context(tokens)
```
