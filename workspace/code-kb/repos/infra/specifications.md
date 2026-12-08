---
title: infra 基础设施层规格、配置与特性开关
type: specifications
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - deepagent/spec.py:DeepWorkerSpec
  - backends/factory.py:BackendFactory.create()
  - backends/permissions.py:WorkspacePathGuard()
  - tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - deepagent/subagents.py:build_worker_middlewares()
  - deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - deepagent/runner.py:DeepAgentWorkerRunner.run()
  - default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
confidence: medium
status: active
template_version: "2.0"
coverage: partial
last_verified: 2026-12-08
---

# infra 规格、配置与特性开关

> 本仓可配置行为集中在两处：①`DeepWorkerSpec` 不可变配置模型（每个 worker 一份）；②`BackendFactory` 后端档位。
> 二者的加载流为「`AggregatedToolRegistry` 扫描 → `DeepAgentRuntimeFactory.build_worker()` 装配 → `create_deep_agent()` 编译 → `DeepAgentWorkerRunner` 懒加载缓存」。
> 特性开关决定了 Shell 可用性、上下文治理、遥测与多挂载隔离是否生效。硬约束与容量数值见 [[repos/infra/constraints]]。

## 规格参数速查

| 规格类别 | 详见 | 关键项速查 |
|---|---|---|
| 容量上限与档位 | [[repos/infra/constraints#4. 规格约束]] | `recursion_limit` 默认 80（SkillExecutorAgent 覆盖 120）、后端三档 + `composite` |
| 性能规格 | [[repos/infra/constraints#4. 规格约束]] | Shell 超时 60s、脚本执行 300s、输出截断 24,000 字符、`keep_recent` 折叠条数 |
| 内存/资源预算 | [[repos/infra/constraints#4. 规格约束]] | `ephemeral`/`/scratch/**` 纯内存、中间件单文件 ≤150 行 |

## 1. 可配置项

| 类别 | 配置项 | 默认值 | 默认值来源 | 取值范围 | 作用范围 | 下发范围 | 来源 | 关联 |
|---|---|---|---|---|---|---|---|---|
| 全局行为 | `DeepWorkerSpec.worker_name` | 必填无默认 | hardcoded | 字符串 | 单 worker | 装配期一次性 | code:deepagent/spec.py:DeepWorkerSpec | [[repos/infra/overview]] |
| 全局行为 | `DeepWorkerSpec.system_prompt` | 必填无默认 | hardcoded | 字符串 | 单 worker | 装配期一次性 | code:deepagent/spec.py:DeepWorkerSpec | [[repos/infra/architecture]] |
| 特性开关 | `backend_profile` | `"ephemeral"` | hardcoded | `ephemeral`/`wiki_restricted`/`local_sandbox`(+`composite`) | 单 worker | `BackendFactory.create()` | code:backends/factory.py:BackendFactory.create() | [[#3. 特性开关]] |
| 全局行为 | `workspace_root` | `None` | hardcoded | 绝对路径 | 单 worker | 后端构造与路径校验 | code:deepagent/spec.py:DeepWorkerSpec | [[#4. 配置验证规则]] |
| 全局行为 | `allowed_roots` | `()` | hardcoded | 路径元组 | 单 worker | 后端 + 工具注册表 | code:backends/permissions.py:WorkspacePathGuard() | [[#4. 配置验证规则]] |
| 全局行为 | `extra_path_rules` | `()` | hardcoded | `PathAccessRule` 元组 | 单 worker | `WorkspacePathGuard` | code:backends/permissions.py:PathAccessRule | [[#4. 配置验证规则]] |
| 特性开关 | `mount_routes` | `{}` | hardcoded | 虚拟挂载点 → 后端映射 | 单 worker | `composite` 后端路由 | code:deepagent/spec.py:DeepWorkerSpec | [[#3. 特性开关]] |
| 特性开关 | `enable_shell` | `False` | hardcoded | `True`/`False` | 单 worker | `GuardedLocalSandboxBackend` | code:deepagent/spec.py:DeepWorkerSpec | [[#3. 特性开关]] |
| 规格参数(启动只读) | `shell_timeout_sec` | `60.0` | hardcoded | 正浮点（示例 120.0） | 单 worker | 沙箱超时熔断 | code:backends/sandbox.py:GuardedLocalSandboxBackend | [[#取值变更影响]] |
| 全局行为 | `skills_dirs` | `()` | hardcoded | 目录元组 | 单 worker | `SkillCatalog`/`SkillLoader` | code:deepagent/spec.py:DeepWorkerSpec | [[#2. 配置加载]] |
| 特性开关 | `memory_files` | `()` | hardcoded | 文件元组（如 `/memories/AGENTS.md`） | 单 worker | 持久化 Store 挂载 | code:deepagent/spec.py:DeepWorkerSpec | [[#3. 特性开关]] |
| 特性开关 | `internal_subagents` | `()` | hardcoded | 子智能体配置元组 | 单 worker | 主 Worker `task()` 派发 | code:deepagent/spec.py:DeepWorkerSpec | [[#3. 特性开关]] |
| 全局行为 | `local_interrupt_on` | `{}` | hardcoded | 工具名 → 中断策略 | 单 worker | 人工审批门 | code:deepagent/spec.py:DeepWorkerSpec | [[repos/infra/architecture]] |
| 特性开关 | `enable_telemetry` | `True` | hardcoded | `True`/`False` | 单 worker | 遥测中间件挂载 | code:deepagent/subagents.py:build_worker_middlewares() | [[#3. 特性开关]] |
| 规格参数(启动只读) | `recursion_limit` | `80` | hardcoded | 正整数（`SkillExecutorAgent` 覆盖为 120） | 单 worker | LangGraph 图编译 | code:deepagent/spec.py:DeepWorkerSpec | [[#取值变更影响]] |
| 特性开关 | `enable_in_task_compaction` | 示例值 `True`（文档未显式声明默认值，待核实） | hardcoded | `True`/`False` | 单 worker | 内层滑动窗口折叠 | code:deepagent/spec.py:DeepWorkerSpec | [[#3. 特性开关]] |
| 规格参数(启动只读) | `in_task_keep_recent` | 示例值 `12`（文档未显式声明默认值，待核实） | hardcoded | 正整数 | 单 worker | 折叠保留最近轨迹条数 | code:middlewares/deepagent_context_window.py:DeepAgentContextWindowMiddleware | [[#取值变更影响]] |

## 2. 配置加载

### 初始化阶段

| 阶段 | 加载内容 | 顺序 | 跨模块职责 | 来源 | 关联 |
|---|---|---|---|---|---|
| 工具目录扫描 | `AggregatedToolRegistry.build_from_catalog()` 递归扫描包内 `@register_provider`（`GitToolProvider` priority=20、`McpToolProvider` priority=30） | 1 | Provider 只需标注装饰器；注册中心负责 `inspect.signature` 反射注入 | code:tools/registry.py:AggregatedToolRegistry.build_from_catalog() | [[repos/infra/architecture]] |
| 后端装配 | `BackendFactory.create(profile, workspace_root, allowed_roots, enable_shell, shell_timeout_sec)` | 2 | 沙箱、文件系统、权限校验由 `backends/` 内部完成 | code:backends/factory.py:BackendFactory.create() | [[#3. 特性开关]] |
| 工具过滤 | 过滤与 DeepAgents 原生保留名（`ls`/`read_file`/`write_file`/`edit_file`/`glob`/`grep`/`execute`/`task`/`write_todos`）冲突的自定义工具 | 3 | 保留 `BatchFileToolProvider`、`GitToolProvider` 增强工具 | code:deepagent/factory.py:DeepAgentRuntimeFactory.build_worker() | [[repos/infra/constraints]] |
| 技能解析 | 解析 `skills_dirs` → `SkillCatalog` 权限隔离 → `DeepAgentSkillLoader` 输出虚拟根目录 | 4 | 原生 `SkillsMiddleware` 按需渐进式披露 `SKILL.md` | code:skills/skill_loader.py:DeepAgentSkillLoader | [[repos/infra/api-surface]] |
| 环境契约渲染 | 加载工作区 `AGENTS.md`，渲染 `{{WORKSPACE_ROOT}}`、`{{OS_NAME}}`，同步注入主/子智能体 | 5 | 主/子智能体共享同一份运行时契约 | code:deepagent/subagents.py:build_worker_middlewares() | [[repos/infra/overview]] |
| 中间件组装 | 按洋葱顺序挂载 Guard → Telemetry → ContextWindow → ToolSanitizer，末端接 `ResilientChatModel` | 6 | 中间件顺序即调用顺序，不可随意调换 | code:deepagent/subagents.py:build_worker_middlewares() | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |
| 图编译 | `create_deep_agent()` 生成 LangGraph 图实例 | 7 | 编译结果由 `DeepAgentWorkerRunner` 懒加载缓存 | code:deepagent/factory.py:DeepAgentRuntimeFactory.build_worker() | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |

### 配置恢复

| 恢复层次 | 恢复内容 | 顺序依赖 | 跨模块职责 | 来源 | 关联 |
|---|---|---|---|---|---|
| 进程级 | `infra/__init__.py` 注入 `PYTHONUTF8=1` 全局环境变量 | 必须先于任何文件读写 | 上层无需关心编码 | code:__init__.py | [[repos/infra/constraints]] |
| worker 级 | 首次 `run()` 时从洋葱链 `extract_chat_models()` 提取主备 `BaseChatModel` 并缓存 | 依赖中间件链已装配 | 缓存一次、后续复用，无需改 `app/llm_factory.py` | code:deepagent/spec.py:extract_chat_models() | [[repos/infra/architecture]] |
| 请求级 | `bind_observability_context(trace_id/session_id/is_verbose/stream_queue)`，结束 `reset_observability_context(tokens)` | 必须成对，位于 `finally` | 协程安全，无损重置 | code:observability.py:bind_observability_context() | [[repos/infra/api-surface]] |

## 3. 特性开关

| 类别 | 开关 | 默认 | 开启行为 | 关闭行为 | 影响范围 | 依赖特性 | 来源 | 关联 |
|---|---|---|---|---|---|---|---|---|
| 运行时配置 | `backend_profile="ephemeral"` | 默认档 | `StateBackend()` 纯内存，无 `execute` 工具 | — | 无宿主机副作用 | — | code:backends/factory.py:BackendFactory.create() | [[repos/infra/constraints]] |
| 运行时配置 | `backend_profile="wiki_restricted"` | — | `/debug/**` 可读写；`/gold/**`、`/release/**` 只读 | — | 知识四层治理 | `WIKI_THREE_STAGE_RULES` | code:backends/permissions.py:WIKI_THREE_STAGE_RULES | [[repos/infra/constraints]] |
| 运行时配置 | `backend_profile="local_sandbox"` | — | 解锁文件系统工具 + Shell | — | 深度执行 | `enable_shell` | code:backends/sandbox.py:GuardedLocalSandboxBackend | [[repos/infra/architecture]] |
| 运行时配置 | `backend_profile="composite"`（SPEC Phase 2，待实施） | — | `/repo/**` 只读、`/wiki/**` 三阶段、`/scratch/**` 纯内存，同会话隔离挂载 | — | 多挂载点隔离 | `mount_routes` | code:SPEC.md:§3.1 | [[repos/infra/architecture]] |
| 运行时配置 | `enable_shell` | `False` | 允许 Shell 执行（带超时熔断/截断/反退化拦截） | 无 `execute` 能力 | 仅 `local_sandbox` 有意义 | `shell_timeout_sec` | code:deepagent/spec.py:DeepWorkerSpec | [[repos/infra/constraints]] |
| 运行时配置 | `enable_in_task_compaction` | 示例 `True`（待核实） | 单次长任务对早期长输出 `ToolMessage` 折叠为摘要 | 轨迹全量保留，可能撑爆窗口 | 上下文治理 | `in_task_keep_recent` | code:middlewares/deepagent_context_window.py:DeepAgentContextWindowMiddleware | [[repos/infra/constraints]] |
| 运行时配置 | `enable_telemetry` | `True` | 挂载 `DeepAgentTelemetryMiddleware`，输出主/子智能体心跳 | 无轮次遥测数据 | 可观测性 | — | code:deepagent/subagents.py:build_worker_middlewares() | [[repos/infra/api-surface]] |
| 运行时配置 | `internal_subagents` | `()` | 主 Worker 可 `task()` 并行派发隔离上下文子智能体 | 只能主上下文串行分析 | 上下文噪音治理 | — | code:SPEC.md:§3.3 | [[repos/infra/flows/worker构建与中间件装配/分支主题]] |
| 运行时配置 | `memory_files` | `()` | 挂载 `/memories/AGENTS.md` 持久化跨会话经验 | 无跨会话记忆 | 执行器自我进化 | `BaseStore` | code:SPEC.md:§3.3 | [[repos/infra/overview]] |
| 编译宏/环境 | `PYTHONUTF8=1`（包门面注入） | 开启 | 全进程 UTF-8 默认编码 | 需手工处理 GBK 混合编码 | 全仓 | — | code:__init__.py | [[repos/infra/constraints]] |
| 函数指针/链式裁减 | 原生保留名工具去重 | 开启 | 自定义同名工具被丢弃 | 与 DeepAgents 原生工具冲突报错 | 工具集合 | — | code:deepagent/factory.py:DeepAgentRuntimeFactory.build_worker() | [[repos/infra/constraints]] |

## 4. 配置验证规则

| 配置项 | 校验规则 | 拒绝码/行为 | 来源 | 关联 |
|---|---|---|---|---|
| 任意文件访问路径 | 必须位于 `allowed_roots` 内且不命中敏感黑名单（`.env`、`.env.*`、`*.pem`、`*.key`、`.git/**`） | 结构化错误返回 LLM 自主纠偏；映射为 `integration.path_access_denied`（`PermissionError` 规则） | code:backends/permissions.py:WorkspacePathGuard() | [[repos/infra/constraints]] |
| `wiki_restricted` 写操作 | `gold/`、`release/` 禁止 `write`/`edit` | `[SECURITY]` 拒绝错误 | code:backends/permissions.py:WIKI_THREE_STAGE_RULES | [[repos/infra/constraints]] |
| 沙箱命令内容 | 超长命令不得夹带 `python -c open()` / `Set-Content` 等写文件动作 | `[TOOL_POLICY]` 拦截（反退化） | code:backends/sandbox.py:GuardedLocalSandboxBackend | [[repos/infra/constraints]] |
| `DeepWorkerSpec` 字段 | frozen Pydantic 校验，Python 3.11 兼容；新增字段必须带安全默认值 | 校验期抛 `ValidationError` → `output.validation_error` | code:deepagent/spec.py:DeepWorkerSpec | [[#取值变更影响]] |
| 工具入参路径 | 物理绝对路径或误加工作区目录名（如 `/workspace/ds-build`）静默归一化为 `/ds-build` | 静默纠偏，不报错 | code:middlewares/deepagent_tool_sanitizer.py:DeepAgentToolSanitizerMiddleware | [[repos/infra/api-surface]] |
| 网关请求体 | 单批内容过长会被网关截断返回 400 | `model.bad_request`（提示缩小任务范围）；瞬态 JSON 截断先原地重发 1 次 | code:default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | [[repos/infra/constraints]] |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `shell_timeout_sec` 调小 | 长命令被提前熔断 | 沙箱执行成功率下降，需同步评估重试策略 | [[repos/infra/constraints]] |
| `recursion_limit` 调整 | 图编译参数变化 | 深度任务可迭代轮次；过低导致任务被截断 | [[#3. 特性开关]] |
| `in_task_keep_recent` 调整 | 折叠策略变化 | 上下文长度与早期信息保真度反向变化 | [[repos/infra/constraints]] |
| 新增 `DeepWorkerSpec` 字段 | 必须追加带默认值的可选字段 | 存量调用方零报错；严禁修改既有必填字段签名 | [[repos/infra/constraints]] |
| `backend_profile` 切换 | 工具可用集合变化 | `ephemeral` 无 `execute`，`local_sandbox` 解锁 Shell | [[repos/infra/architecture]] |
| 中间件顺序调整 | 洋葱链装配 | 清洗/遥测/折叠/纠偏先后语义全部改变 | [[repos/infra/flows/worker构建与中间件装配/主干流程]] |

## 规格影响的页面

- 可配置项 → [[repos/infra/api-surface]] [[repos/infra/api-depend]]
- 配置加载 → [[repos/infra/flows/worker构建与中间件装配/主干流程]] [[repos/infra/flows/worker构建与中间件装配/主干流程]]
- 特性开关 → [[repos/infra/flows/worker构建与中间件装配/分支主题]] [[repos/infra/constraints]]
- 配置验证规则 → [[repos/infra/api-surface]] [[repos/infra/constraints]]
