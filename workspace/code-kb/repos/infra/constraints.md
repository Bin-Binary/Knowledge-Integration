---
title: infra 基础设施层设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - SPEC.md
  - README.md
  - backends/permissions.py
  - backends/sandbox.py
  - backends/factory.py
  - deepagent/spec.py
  - deepagent/subagents.py
  - middlewares/deepagent_bridge.py
  - registry_exception_mapper.py
  - exceptions.py
  - default_exception_specs.py
confidence: medium
status: active
---

# infra 设计约束与规格

> 最不可违反的底线：`infra/` 是纯底层能力库，**绝不反向依赖** `components/`、`graphs/`、`app/`；所有文件与命令执行必须经 `WorkspacePathGuard` 与受控后端；任何异常必须被标准化为可分类错误，绝不炸穿 LangGraph 状态图。
> 覆盖范围：安全隔离、编码兼容、失败语义、性能与容量、纵向兼容。架构全景见 [[repos/infra/architecture]]。

## 设计原则与约束缘由

- **依赖倒置（DIP）+ 四层隔离（graphs / components / infra / protocols）**：基础设施只被依赖、不反向依赖，保证上层可替换（(低置信度) 源自 SPEC §1.1 表述）。
- **开放封闭（OCP）**：五类扩展维度（工具源、横切中间件、异常规则、外部技能、存储/模型后端）均通过注册/声明/协议适配完成，不改注册中心（`README.md` 横向扩展机制表）。
- **第三方防腐层（ACL）**：`deepagents`、`langchain` 原生类型（`BaseChatModel`、`ReadResult`、`ModelRequest`、`ToolCallRequest`）全部隔离在 `infra/` 内部，跨界数据只用平台自有不可变 Pydantic 模型。

## 约束分类索引

| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 7 |
| 功能特性约束 | [[#2. 功能特性约束]] | 12 |
| 业务规则约束 | [[#3. 业务规则约束]] | 12 |
| 规格约束 | [[#4. 规格约束]] | 10 |
| 硬件约束 | [[#5. 硬件约束]] | 3 |
| 安全约束 | [[#6. 安全约束]] | 7 |
| 版本限定约束 | [[#7. 版本限定约束]] | 4 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | `ephemeral` 档不支持 Shell | 纯内存 `StateBackend()`，不暴露 `execute` 工具，零宿主机副作用 | code:backends/factory.py:BackendFactory.create() | [[repos/infra/architecture]] |
| 场景支持 | `wiki_restricted` 仅 `debug/` 可写 | `gold/`、`release/` 强制只读，专供 `components/internal_knowledge` 使用 | code:backends/permissions.py:WIKI_THREE_STAGE_RULES | [[repos/infra/flows/受控文件与命令执行/主干流程]] |
| 场景支持 | `composite` 多挂载点（Phase 2 待实施） | `/repo/**` 只读、`/wiki/**` 三阶段、`/scratch/**` 纯内存，同会话隔离挂载 | code:SPEC.md:§3.1 | [[repos/infra/architecture]] |
| 场景支持 | MCP 单服务失败降级 | 连接池按服务隔离，单点失败跳过不阻塞其余服务 | code:mcp/client_manager.py:McpClientManager | [[repos/infra/api-surface]] |
| 可配置参数 | `enable_shell` 与 `shell_timeout_sec` 必须成对设定 | 开启 Shell 却未设合理超时会挂死执行链 | code:backends/sandbox.py:GuardedLocalSandboxBackend | [[repos/infra/specifications]] |
| 接口规格 | `DeepAgentWorkerRunner` 同步构造、异步懒加载 | 构造函数不得做 IO；首次 `run()` 才编译图并缓存 | code:deepagent/runner.py:DeepAgentWorkerRunner.run() | [[repos/infra/api-surface]] |
| 接口规格 | 平台接线契约由 `app/container.py` 注入 | 需注入 `exception_mapper` 与 `workspace_root`；`extract_chat_models()` 自动解包洋葱链 | code:SPEC.md:§4 | [[repos/infra/api-surface]] |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 零反向依赖 | `infra/` 下所有 `.py` 不得 `import components/graphs/app` | 循环依赖、分层塌陷，验收项 1 失败 | code:SPEC.md:§6 | [[repos/infra/architecture]] |
| 设计原则 | 中间件单一职责 | 每个中间件控制在 150 行内，只做一件事 | 洋葱链语义混乱、无法独立测试 | code:README.md:横向扩展机制 | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |
| 初始化恢复 | 工具扫描先于后端装配先于图编译 | `build_from_catalog()` → `build_worker()` → `create_deep_agent()` 顺序固定 | 工具缺失、图编译期取不到后端 | code:deepagent/factory.py:DeepAgentRuntimeFactory.build_worker() | [[repos/infra/specifications]] |
| 初始化恢复 | 中间件洋葱顺序固定 | Guard → Telemetry → ContextWindow → ToolSanitizer → `ResilientChatModel` | 清洗晚于推理、容灾重复实现 | code:deepagent/subagents.py:build_worker_middlewares() | [[repos/infra/specifications]] |
| 初始化恢复 | `create_deep_agent()` 前必须过滤保留名工具 | 丢弃 `ls`/`read_file`/`write_file`/`edit_file`/`glob`/`grep`/`execute`/`task`/`write_todos` 同名自定义工具 | 工具注册冲突，原生工具被覆盖失效 | code:SPEC.md:§3.4 | [[repos/infra/specifications]] |
| 兼容性 | 包门面隔离墙 | 上层只从 `infra` 顶层导入；子包拆分保留兼容垫片 `infra/deepagent_runtime.py` | 存量调用方与测试大面积报错 | code:__init__.py | [[#7. 版本限定约束]] |
| 兼容性 | 契约增量演进 | `DeepWorkerSpec` 新增开关一律追加带安全默认值字段，不改既有必填字段 | 存量 spec 构造失败 | code:deepagent/spec.py:DeepWorkerSpec | [[repos/infra/specifications]] |
| 特性开关 | 裁减由后端档位实现 | 关闭 `enable_shell` 后无 `execute`；档位缺失导致能力与预期不符 | 误以为可执行 Shell 而任务失败 | code:backends/factory.py:BackendFactory.create() | [[repos/infra/specifications]] |
| 回调检查 | `GraphInterrupt`/`Interrupt` 严格透传 | `DeepAgentGuardMiddleware` 仅放行原生控制流异常，其余全部标准化 | 吞没人工审批中断信号，审批门失效 | code:middlewares/deepagent_bridge.py:DeepAgentGuardMiddleware | [[#6. 安全约束]] |
| 场景级联 | 主模型失败 → 备用模型 → 异常映射 | 切换 `backup_model` 重试；双双失败经 `RegistryExceptionMapper` → `FailureContext` → `DeepAgentExecutionError` → 主图 `recovery_node` | 单点故障直接冒泡，无降级路径 | code:middlewares/deepagent_bridge.py:map_deepagent_exception() | [[#3. 业务规则约束]] |
| 场景级联 | 瞬态 400 先原地重发再切换 | 网关长响应/参数序列化截断导致的 `BadRequestError` 先原地重发 1 次 | 无谓的模型切换，浪费配额与时延 | code:middlewares/model_failover.py:is_transient_gateway_bad_request() | [[repos/infra/specifications]] |
| 回退策略 | 文件系统异常不炸图 | 越权与 IO 异常转结构化错误返回 LLM 自主纠偏 | 单次误操作导致整个状态图崩溃 | code:backends/filesystem.py:GuardedFilesystemBackend | [[#3. 业务规则约束]] |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 路径三重校验 | `allowed_roots` 白名单 + 敏感文件黑名单 + `PathAccessRule`，全部通过才放行 | 越权读写、密钥泄漏 | code:backends/permissions.py:WorkspacePathGuard() | [[#6. 安全约束]] |
| 业务逻辑 | 三阶段写入边界 | `/debug/**` 可 `read/write/edit/glob/grep`；`/gold/**`、`/release/**` 只读 | 已发布知识被篡改，验收项 2 失败 | code:backends/permissions.py:WIKI_THREE_STAGE_RULES | [[repos/infra/constraints]] |
| 业务逻辑 | 技能可见性按 agent 隔离 | `SkillCatalog` 按 `global`/`agents` 权限过滤，`*` 表示全开放 | 越权调用高权限技能 | code:skills/catalog_loader.py:SkillCatalog | [[#6. 安全约束]] |
| 业务逻辑 | 错误码点分命名 | `intent.low_confidence`、`model.rate_limited`、`output.truncated`、`integration.path_access_denied` 等 | 上层无法按码分支处置 | code:exceptions.py:AgentBusinessError() | [[repos/infra/api-surface]] |
| 迁移规则 | 兼容垫片保留期 | `infra/deepagent_runtime.py` 仅做重导出委派，不承载新逻辑 | 新旧两套入口行为分叉 | code:deepagent_runtime.py | [[#7. 版本限定约束]] |
| 并发 | 遥测上下文协程安全 | 一律通过 `contextvars` 绑定/重置，禁止全局可变状态 | 并发请求间 trace 串号 | code:observability.py:bind_observability_context() | [[repos/infra/api-surface]] |
| 并发 | 图实例懒加载缓存 | 首次编译后缓存复用，避免每请求重复编译 | 启动耗时放大、并发下重复编译 | code:deepagent/runner.py:DeepAgentWorkerRunner.run() | [[repos/infra/specifications]] |
| 可靠性 | 上下文必须成对绑定/重置 | `bind_observability_context` 与 `reset_observability_context(tokens)` 成对出现于 `finally` | 上下文泄漏至后续请求 | code:observability.py:reset_observability_context() | [[repos/infra/api-surface]] |
| 可靠性 | 伪终止自动续推 | 模型因截断或仅输出过渡语而未发出 `tool_calls` 时，中间件判定为假结束并续推 | 长任务被误判完成 | code:middlewares/deepagent_context_window.py:DeepAgentContextWindowMiddleware | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |
| 可靠性 | 异常映射具备异常链遍历与脱敏 | `RegistryExceptionMapper` 需穿透异常链并脱敏敏感信息 | 错误码误判、敏感信息外泄 | code:registry_exception_mapper.py:RegistryExceptionMapper | [[#6. 安全约束]] |
| 资源内存 | 大结果折叠而非删除 | 早期长 `ToolMessage` 折叠为摘要，永久保留初始任务指令 | 丢失任务目标导致跑偏 | code:middlewares/deepagent_context_window.py:DeepAgentContextWindowMiddleware | [[#4. 规格约束]] |
| 取舍缺陷 | 沙箱写文件被降级为禁止 | 不靠静态分析判定命令安全性，直接拦截超长命令夹带写文件 | 部分合法"脚本内造临时文件"场景被误拦（已知取舍） | code:backends/sandbox.py:GuardedLocalSandboxBackend | [[#4. 规格约束]] |

## 4. 规格约束

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | `recursion_limit` | 80（`SkillExecutorAgent` 覆盖 120） | 运行时可配（每 worker） | 图执行提前终止，任务不完整 | code:deepagent/spec.py:DeepWorkerSpec | — | [[repos/infra/specifications]] |
| 容量 | `in_task_keep_recent` | 示例 12 条（默认值文档未声明） | 运行时可配 | 越界由折叠策略决定保留窗口 | code:middlewares/deepagent_context_window.py | 待核实默认值 | [[repos/infra/specifications]] |
| 性能 | 沙箱命令超时 | 60s（示例可配 120s） | 运行时可配 | 超时熔断并返回错误 | code:backends/sandbox.py:GuardedLocalSandboxBackend | — | [[repos/infra/specifications]] |
| 性能 | 受控脚本执行超时 | 300s | 编译期固定 | 超时终止脚本 | code:skills/script_tool_factory.py | — | [[repos/infra/api-surface]] |
| 性能 | 沙箱输出截断 | 24,000 字符 | 编译期固定 | 超出部分截断，仅保留前段 | code:backends/sandbox.py:GuardedLocalSandboxBackend | — | [[repos/infra/constraints]] |
| 性能 | 批量文件工具 | `BatchFileToolProvider`（`builtin__read_multiple_files` 等，priority=20） | 编译期固定 | — | code:tools/batch_file_tools.py | 用于消除多文件 N+1 往返耗时 | [[repos/infra/api-surface]] |
| 性能 | 工具 Provider 优先级 | `GitToolProvider`=20、`McpToolProvider`=30、`SkillScriptToolProvider`=20 | 编译期固定（装饰器参数） | 冲突时按优先级排序 | code:tools/registry.py:ToolProviderCatalog | — | [[repos/infra/architecture]] |
| 内存 | `ephemeral`/`/scratch/**` | 纯内存、任务结束自动销毁 | 运行时选择档位 | — | code:backends/factory.py:BackendFactory.create() | — | [[repos/infra/specifications]] |
| 内存 | `bge-small-zh-v1.5` 本地向量模型 | `LocalSentenceEmbedder` 默认模型 | 编译期固定 | — | code:vector/local_embedder.py | SPEC 另提 `bge-m3` | [[repos/infra/api-surface]] |
| 内存 | 中间件单文件规模 | ≤150 行 | 编码约定 | 超限应拆分 | code:README.md:新增横切治理 | 为约定非硬校验 | [[#2. 功能特性约束]] |

## 5. 硬件约束

| 类别 | 约束 | 描述 | 来源 | 影响 | 关联 |
|---|---|---|---|---|---|
| 板型能力 | Windows 扩展路径前缀兼容 | 覆写 `_strip_win_prefix` 与 `_resolve_path` 处理 `\\?\` 前缀 | code:backends/filesystem.py:GuardedFilesystemBackend | 否则长路径读写失败 | [[repos/infra/architecture]] |
| 板型能力 | Windows 代码页强制切换 | 沙箱执行前 `chcp 65001` 并设 `PYTHONIOENCODING="utf-8"` | code:backends/sandbox.py:GuardedLocalSandboxBackend | 否则中文输出乱码 | [[#6. 安全约束]] |
| 硬件开关 | POSIX 侧依赖 bash 动态探测 | 沙箱启动期探测 Git Bash/bash 可执行路径 | code:backends/sandbox.py:GuardedLocalSandboxBackend | 未探测到 bash 则 Shell 能力不可用 | [[repos/infra/specifications]] |

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 敏感文件绝对黑名单 | `.env`、`.env.*`、`*.pem`、`*.key`、`.git/**` 一票否决 | code:backends/permissions.py:WorkspacePathGuard() | 凭据与密钥泄漏 | [[repos/infra/architecture]] |
| 越出工作区即拦截 | 任何超出 `allowed_roots` 的路径访问被拒绝并映射为 `integration.path_access_denied` | code:default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | 宿主机越权访问 | [[repos/infra/constraints]] |
| 已发布知识只读 | `/gold/**`、`/release/**` 的 `write`/`edit` 返回 `[SECURITY]` | code:backends/permissions.py:WIKI_THREE_STAGE_RULES | 合规知识被篡改 | [[repos/infra/flows/受控文件与命令执行/主干流程]] |
| 反退化护栏 | 超长命令夹带写文件动作返回 `[TOOL_POLICY]` | code:backends/sandbox.py:GuardedLocalSandboxBackend | 绕过编辑纪律后门写入 | [[#3. 业务规则约束]] |
| 命令执行不挂起 | `stdin=DEVNULL`，防交互式命令阻塞执行链 | code:backends/sandbox.py:GuardedLocalSandboxBackend | 执行线程挂死 | [[#4. 规格约束]] |
| 敏感信息脱敏 | 异常映射与日志过滤器统一脱敏 | code:registry_exception_mapper.py:RegistryExceptionMapper | 日志泄漏密钥/令牌 | [[repos/infra/api-surface]] |
| 审批中断不可吞没 | `GraphInterrupt`/`Interrupt` 严格透传，不参与异常标准化 | code:middlewares/deepagent_bridge.py:DeepAgentGuardMiddleware | 人工审批门被绕过 | [[#2. 功能特性约束]] |

## 7. 版本限定约束

| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| `composite` 多挂载点后端 | Phase 2 待实施 | Phase 2 在 `BackendFactory` 落地并接入知识采集 | code:SPEC.md:§5 | [[repos/infra/specifications]] |
| `internal_subagents` 并行深挖 | Phase 3 待实施 | 为 `SkillExecutorAgent` 装配只读 `code_explorer` | code:SPEC.md:§5 | [[repos/infra/flows/worker构建与中间件装配/分支主题]] |
| `memory_files` 跨会话记忆 | Phase 3 待实施 | 挂载持久化 `BaseStore` 与 `/memories/AGENTS.md` | code:SPEC.md:§5 | [[repos/infra/architecture]] |
| `deepagent_runtime.py` 兼容垫片 | 仅重导出委派，不再承载新逻辑 | 待存量调用方迁移完成后可评估移除 | code:deepagent_runtime.py | [[#2. 功能特性约束]] |

## 变更检查单

| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 新增中间件 | 洋葱链挂载位置、主/子智能体同构生效、≤150 行 | 设计原则/初始化恢复 | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |
| 新增 `DeepWorkerSpec` 字段 | 必须带安全默认值、不改既有必填字段、frozen 校验通过 | 兼容性 | [[repos/infra/specifications]] |
| 修改路径权限规则 | `allowed_roots`、黑名单、`WIKI_THREE_STAGE_RULES`、`PathAccessRule` 全线一致 | 安全约束 | [[#6. 安全约束]] |
| 修改异常映射表 | 规则优先级顺序、`error_code` 唯一性、脱敏与异常链遍历 | 可靠性/安全 | [[repos/infra/api-surface]] |
| 新增工具 Provider | `@register_provider` 优先级、保留名去重、反射注入签名 | 容量/初始化恢复 | [[repos/infra/specifications]] |
| 切换后端档位 | Shell 可用性、`enable_shell`/`shell_timeout_sec` 成对配置、`execute` 工具暴露 | 特性开关/场景支持 | [[repos/infra/architecture]] |
| 调整沙箱超时或截断 | 长命令熔断行为、输出完整性、下游解析假设 | 性能/可靠性 | [[#4. 规格约束]] |
| 修改 `__init__.py` 导出面 | 顶层 API 兼容、垫片是否仍可委派、`PYTHONUTF8` 注入时机 | 兼容性 | [[#7. 版本限定约束]] |
| 引入第三方框架新类型 | 必须在 `infra/` 内完成 ACL 转换，禁止外泄原生类型 | 设计原则 | [[#2. 功能特性约束]] |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `shell_timeout_sec` | 修改 worker spec 或 `BackendFactory.create` | 长任务成功率与熔断频次 | [[repos/infra/specifications]] |
| `recursion_limit` | 修改 worker spec | 深度任务可迭代轮次 | [[#4. 规格约束]] |
| `in_task_keep_recent` | 修改 worker spec | 上下文长度 vs 早期信息保真度 | [[#4. 规格约束]] |
| 黑名单后缀 | 修改 `permissions.py` | 全仓文件访问准入 | [[#6. 安全约束]] |
| 异常 spec 优先级 | 修改 `default_exception_specs.py` | 错误码归因结果与用户提示 | [[repos/infra/api-surface]] |

## 约束影响的页面

- 业务场景约束 → [[repos/infra/api-surface]] [[repos/infra/architecture]]
- 功能特性约束 → [[repos/infra/flows/worker构建与中间件装配/主干流程]] [[repos/infra/flows/worker构建与中间件装配/主干流程]]
- 业务规则约束 → [[repos/infra/data-models]] [[repos/infra/api-surface]]
- 规格约束 → [[repos/infra/api-surface]] [[repos/infra/data-models]]
- 硬件约束 → [[repos/infra/architecture]]
- 安全约束 → [[repos/infra/architecture]] [[repos/infra/constraints]]
- 版本限定约束 → [[repos/infra/architecture]] [[repos/infra/overview]]
