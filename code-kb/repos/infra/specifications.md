---
title: infra 规格、配置与特性开关
type: specifications
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - doc:SPEC.md §1 架构定位与职责边界
  - doc:SPEC.md §3 核心模块详细规范
  - doc:README.md §核心模块解析
  - doc:README.md §横向扩展与纵向兼容工程规范
confidence: medium
status: active
template_version: "2.0"
coverage: partial
last_verified: 2026-12-08
---

# infra 规格、配置与特性开关
> `infra` 是四层隔离中的底层能力库 + 深度执行运行时：LLM 适配与主备容灾、受控文件系统/沙箱后端、正交中间件链、声明式异常映射、可观测性、工具自发现注册、技能与 MCP 扩展、向量存储。本页只记录"运行时可改什么、怎么加载、开不开"，硬性数值统一在 [[repos/infra/constraints]]。
> **一致性声明（以代码为准）**：① SPEC 称运行时为单文件 `deepagent_runtime.py`，代码已拆为 `infra/deepagent/` 子包，前者退化为向后兼容重导出垫片；② SPEC 列出的 `composite` 后端、`batch_file_tools.py`、`skills/script_tool_factory.py`、`skills/tool_provider.py`、`memory_files`/`internal_subagents` 属 §5 标注的 Phase2/3 演进项，代码目录树中不存在的按"未落地"对待。

## 规格参数速查

| 规格类别 | 详见 | 关键项速查 |
|---|---|---|
| 容量上限与档位 | [[repos/infra/constraints#4. 规格约束]] | shell 超时 60s、脚本 300s、输出截断 24000 字符、recursion_limit 80/120 |
| 性能规格 | [[repos/infra/constraints#4. 规格约束]] | `keep_recent=12` 轨迹折叠、嵌入单条毫秒级 |
| 内存/资源预算 | [[repos/infra/resource-analysis]] | 常驻工具注册表、bge-small-zh-v1.5 嵌入模型、Qdrant 外部存储 |

## 1. 可配置项

| 类别 | 配置项 | 默认值 | 默认值来源 | 取值范围 | 作用范围 | 下发范围 | 来源 |
|---|---|---|---|---|---|---|---|
| 全局行为 | `PyWorkerSpec.backend_profile` | `ephemeral` | hardcoded | `ephemeral`/`wiki_restricted`/`local_sandbox` | 单 worker | 构造 `DeepWorkerSpec` 时下发 | code:`infra/deepagent/spec.py:DeepWorkerSpec` |
| 全局行为 | `enable_shell` | `False` | hardcoded | bool | 单 worker | 编译期决定是否挂 `execute` | code:`infra/backends/sandbox.py` |
| 规格参数(运行时只读) | `shell_timeout_sec` | `60.0` | hardcoded | 正浮点 | 单次 execute | 沙箱护栏常量 | code:`infra/backends/sandbox.py` |
| 规格参数(运行时只读) | `recursion_limit` | `80` | hardcoded | 整数（SkillExecutor 为 120） | 单 worker | graph 编译参数 | code:`infra/deepagent/spec.py` |
| 全局行为 | `enable_in_task_compaction` / `in_task_keep_recent` | `True` / `12` | hardcoded | bool / 整数 | 单任务 | 上下文窗口中间件 | code:`infra/middlewares/deepagent_context_window.py` |
| 全局行为 | `enable_telemetry` | `True` | hardcoded | bool | 单 worker | 遥测中间件 | code:`infra/middlewares/deepagent_telemetry.py` |
| 端口配置 | `allowed_roots` / `extra_path_rules` | `()` | hardcoded | 绝对路径元组 / `PathAccessRule` | 后端级 | 路径守卫初始化 | code:`infra/backends/permissions.py` |
| 全局行为 | `skills_dirs` / `internal_subagents` | `()` | hardcoded | 路径元组 / 子智能体声明 | 单 worker | 子智能体编译 | code:`infra/deepagent/subagents.py` |

## 2. 配置加载

### 初始化阶段

| 阶段 | 加载内容 | 顺序 | 跨模块职责 | 来源 |
|---|---|---|---|---|
| 包导入 | `PYTHONUTF8=1` 注入、公共 API 门面导出 | 1 | 上层只从 `infra` 顶层导入，子包内部实现不对外 | code:`infra/__init__.py` |
| 注册表构建 | `AggregatedToolRegistry.build_from_catalog()` 全量扫描 `@register_provider`，按 `priority` 排序（Git/脚本=20、MCP=30） | 2 | Provider 只声明依赖类型，实例化与注入由 `inspect.signature` 反射完成 | code:`infra/tools/registry.py` |
| Worker 编译 | `DeepAgentRuntimeFactory.build_worker()`：`BackendFactory.create()` → 聚合工具并剔除原生保留名 → 渲染 `AGENTS.md`（`{{WORKSPACE_ROOT}}`/`{{OS_NAME}}`）→ 组装中间件 → `create_deep_agent()` | 3 | 主/子智能体共用同构洋葱链 | code:`infra/deepagent/factory.py` |
| 首次调用 | `extract_chat_models()` 从洋葱链剥离主/备 `BaseChatModel`，编译图并缓存 | 4 | 仅执行一次，后续复用 | code:`infra/deepagent/runner.py` |
| 请求执行 | 绑定 `trace_id`/`session_id`/`is_verbose`/`stream_queue` → 清洗 → 推理/工具 → 提取 `AgentStep`/`AgentResponse` | 5 | 结束时无损重置 `contextvars` | code:`infra/observability.py` |

### 配置恢复

| 恢复层次 | 恢复内容 | 顺序依赖 | 跨模块职责 | 来源 |
|---|---|---|---|---|
| 进程级 | 上下文变量重建（trace/stream 队列） | 必须在任何 `ainvoke` 之前 | 主图负责不跨请求泄漏 | code:`infra/observability.py` |
| 图级 | 状态快照断点续跑、待审批中断恢复 | 依赖 `FailureContext` 已序列化 | governance 负责审批门 | code:`infra/deepagent/runner.py` |
| 后端级 | `ephemeral` 状态由 `StateBackend` 内存托管，进程退出即失 | 无持久化恢复能力 | 需要落盘须切 `local_sandbox` | code:`infra/backends/factory.py` |

## 3. 特性开关

| 类别 | 开关 | 默认 | 开启行为 | 关闭行为 | 影响范围 | 来源 |
|---|---|---|---|---|---|---|
| 运行时DB开关 | `enable_shell` | 关 | 解锁 `execute`，经沙箱护栏执行 | 无 Shell 工具，仅文件系统工具可用 | 深度任务可执行能力 | code:`infra/backends/sandbox.py` |
| 运行时DB开关 | `enable_in_task_compaction` | 开 | 中间早期 `ToolMessage` 折叠 + 伪终止自动续推 | 轨迹线性增长，易撞上下文窗口 | 长任务成功率与 token 成本 | code:`infra/middlewares/deepagent_context_window.py` |
| 运行时DB开关 | `enable_telemetry` | 开 | 主/子智能体轮次心跳与耗时上报 | SSE 无遥测事件 | 可观测性 | code:`infra/middlewares/deepagent_telemetry.py` |
| 函数指针裁减 | `backup_model` 未配置 | 空 | 主备切换生效（异步路径） | 单模型失败即抛异常 | 容灾能力 | code:`infra/middlewares/model_failover.py` |
| 函数指针裁减 | `backend_profile=ephemeral` | — | 纯内存后端、零磁盘副作用 | 真实文件系统 + Shell | IO 副作用与安全性 | code:`infra/backends/factory.py` |

## 4. 配置验证规则

| 配置项 | 校验规则 | 拒绝码/行为 | 来源 |
|---|---|---|---|
| 任意路径 | 必须命中 `allowed_roots`、不在敏感黑名单（`.env`、`.env.*`、`*.pem`、`*.key`、`.git/**`）、通过 `PathAccessRule` | `[SECURITY]` 结构化错误回传 LLM 自主纠偏 | code:`infra/backends/permissions.py` |
| `wiki_restricted` 写 | `/gold/**`、`/release/**` 禁止 `write`/`edit` | `[SECURITY]` 拒绝，仅 `debug/**` 可写 | code:`infra/backends/factory.py` |
| `execute` 命令 | 超长命令夹带 `python -c open()`/`Set-Content` 写文件 | `[TOOL_POLICY]` 反退化拦截 | code:`infra/backends/sandbox.py` |
| 自定义工具名 | 不得与 `ls/read_file/write_file/edit_file/glob/grep/execute/task/write_todos` 重名 | 编译期静默过滤 | code:`infra/deepagent/factory.py` |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| 中间件挂载顺序 | 改 `build_worker_middlewares` | 主/子智能体同步生效；错位破坏清洗、折叠与容灾 | [[repos/infra/constraints]] |
| `DeepWorkerSpec` 新增字段 | 追加可选字段 + 默认值 | frozen 模型，改必填签名即破坏存量调用方与离线验收 | [[repos/infra/architecture]] |
| 新增 `backend_profile` | 实现 `BackendProtocol`/`SandboxBackendProtocol` | 由 `BackendFactory` 装配，业务侧零感知（OCP） | [[repos/infra/overview]] |

## 规格影响的页面
- 可配置项 → [[repos/infra/architecture]]、[[repos/infra/resource-analysis]]
- 配置加载/特性开关 → [[repos/infra/overview]]、[[repos/infra/constraints]]

---

## 附录A: 决策追溯

| 决策点 | 选择方案 | 否决方案 | 否决原因 | 选择理由 | 来源 |
|---|---|---|---|---|---|
| 沙箱执行 | 独立 `GuardedLocalSandboxBackend` 统一护栏 | 各工具自行 `subprocess` | 护栏散落、无法统一超时与截断 | 单一收口点，安全与可测性最佳 | SPEC §3.1（低置信度） |
| 工具装配 | 注册表 + `priority` 排序 + 反射注入 | 手工硬编码工具清单 | 新增工具需改动核心工厂，违反 OCP | 扩展点稳定、Provider 自治 | README §横向扩展 |
| 主备容灾 | 仅异步 `awrap_model_call` 层实现 | 同步 + 异步双路径 | 同步路径无 await 机会，重试易阻塞线程 | 收敛于异步路径，代价是同步无容灾 | README §中间件 |
