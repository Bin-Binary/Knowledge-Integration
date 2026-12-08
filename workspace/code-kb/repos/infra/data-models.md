---
title: infra 核心数据结构
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec()
  - sources/infra/backends/permissions.py:PathAccessRule()
  - sources/infra/backends/factory.py:BackendProfile()
  - sources/infra/llm/protocols.py:ModelRecoveryContext()
  - sources/infra/tools/registry.py:ToolProviderSpec()
  - sources/infra/observability/core.py:EvaluationObservation()
confidence: high
status: active
---

# infra 核心数据结构

> `infra` 的数据模型以「不可变配置 + 轻量 dataclass + Protocol 契约」为主：配置层用 pydantic `frozen` 模型防意外修改，运行时上下文用 dataclass 传递。上下游见 [[repos/infra/overview]]、[[repos/infra/architecture]]。

## 1. `DeepWorkerSpec`（pydantic BaseModel，`frozen=True, arbitrary_types_allowed=True`）
单体 DeepAgent 工作节点**不可变**配置规范，是 runner/factory 的唯一配置输入（`deepagent/spec.py:72`）。

| 字段 | 类型 | 默认 | 语义 |
|---|---|---|---|
| `worker_name` | `str` | 必填 | 工作节点唯一名（日志/观测维度） |
| `system_prompt` | `str` | 必填 | 系统提示词 |
| `backend_profile` | `BackendProfile` | `"ephemeral"` | 后端形态，决定副作用边界 |
| `workspace_root` | `Optional[str]` | `None` | 工作根目录（None 用后端默认） |
| `allowed_roots` | `Tuple[str, ...]` | `()` | 允许访问的根目录白名单 |
| `extra_path_rules` | `Tuple[PathAccessRule, ...]` | `()` | 追加路径规则（覆盖默认策略） |
| `enable_shell` | `bool` | `False` | 是否开放 shell 执行 |
| `shell_timeout_sec` | `float` | `60.0` | shell 超时（秒） |
| `skills_dirs` | `Tuple[str, ...]` | `()` | 技能目录根集合 |
| `internal_subagents` | `Tuple[Dict[str, Any], ...]` | `()` | 内部子智能体声明 |
| `local_interrupt_on` | `Dict[str, Any]` | `{}` | 中断点配置（工具级 human-in-the-loop） |
| `enable_telemetry` | `bool` | `True` | 是否开启遥测/观测 |
| `recursion_limit` | `int` | `80` | 递归上限（防失控循环） |
| `enable_in_task_compaction` | `bool` | `True` | 任务内上下文压缩开关 |
| `in_task_keep_recent` | `int` | `12` | 压缩时保留的最近消息条数 |

## 2. `BackendProfile`（`Literal` 类型别名）
`backend/factory.py:18`，三态强制枚举：

| 取值 | 语义 | 副作用边界 |
|---|---|---|
| `ephemeral` | 纯内存 `StateBackend` | 零宿主机副作用 |
| `wiki_restricted` | 知识库三阶段受控后端 | `debug` 可写，`gold`/`release` 强制只读 |
| `local_sandbox` | 本地受限沙箱 | 受 `WorkspacePathGuard` + 超时约束的本地执行 |

## 3. `PathAccessRule` 与 `DEFAULT_DENIED_PATTERNS`
`backends/permissions.py`，路径守卫的规则载体与内置黑名单。

| 结构 | 字段 | 类型 | 语义 |
|---|---|---|---|
| `PathAccessRule` | `pattern` | `str` | `fnmatch` 风格 glob（如 `release/**`） |
| | `operations` | `Tuple[str, ...]` | 受控操作（`read`/`write`/`edit`/`grep` 等） |
| | `mode` | `Literal`（`deny` 等） | 命中后的处置方向 |
| | `reason` | `str` | 拒绝原因（用于异常信息可读性） |
| `DEFAULT_DENIED_PATTERNS` | `Tuple[str, ...]` | 常量 | 默认拦截敏感文件：`.env`、`.env.*`、`*.pem`、`*.key`、`*.p12` 等（另含 Git 内部元数据） |

> 语义要点：规则是**前置拦截**——命中 deny 直接抛异常，不做静默降级；`extra_path_rules` 在 `DeepWorkerSpec` 中按节点追加。

## 4. `ModelRecoveryContext`（dataclass）
`llm/protocols.py`，单次模型调用失败时的**可变**恢复上下文，供恢复策略原样重试或改写后重发。

| 字段 | 类型 | 语义 |
|---|---|---|
| `scene` | `str` | 调用场景标识（决定策略选择与指标维度） |
| `last_error` | `BaseException` | 最近一次异常（用于分类与判定） |
| `messages` | `Any` | 可被策略改写的消息序列 |
| `kwargs` | `Any`（映射） | 可被改写的调用参数（如 `temperature`、`stream`） |

## 5. `ToolProviderSpec` / `ToolProviderCatalog`
`tools/registry.py`，工具提供者的注册表结构。

| 结构 | 字段/成员 | 语义 |
|---|---|---|
| `ToolProviderSpec` | provider 类 + 元信息（包名/名称） | 单个工具提供者的规格描述，登记于 `ToolProviderCatalog._specs: Dict[str, ToolProviderSpec]` |
| `ToolProviderCatalog` | `_specs`、`_discovered_packages`、`register_provider()`、`discover(packages)`、`get_specs()`、`reset()`、`build_from_catalog()` | 全局自发现目录：按包名 `pkgutil` 扫描 → 注册 → 装配出可注入 agent 的工具集 |
| `ToolProviderProtocol` | `get_tools_for_agent(...)` | 单提供者契约，**同步/异步双兼容**（`runtime_checkable`） |

## 6. 观测数据结构
`observability/core.py`，采用「观测记录 + 双插件注册表」模型。

| 结构 | 类型 | 语义 |
|---|---|---|
| `EvaluationObservation` | dataclass | 一次评估的观测记录：场景标识 + 指标结果 + 可视化载荷 |
| `MetricCalculatorProtocol` | Protocol | 指标计算插件契约（输入评估数据，输出指标） |
| `ObservationSinkProtocol` | Protocol | 观测落地插件契约（写文件/上报） |
| `VisualizableProtocol` | Protocol | 可转可视化载荷的插件能力 |
| `MetricRegistry` / `SinkRegistry` | 类（`_BasePluginRegistry[ItemT]` 泛型子类） | 插件注册与发现，新增插件无需改核心 |
| `EvaluationObservabilityDecorator` | 类（装饰器） | 包裹 evaluator，注入指标与 sink |

## 7. 后端与 MCP 运行期数据结构

| 结构 | 来源 | 关键字段/形态 | 语义 |
|---|---|---|---|
| `ExecuteResponse` | `deepagents`（`backends/sandbox.py:88` 返回） | 命令输出 + 退出状态 | shell 执行结果契约 |
| `GrepMatch` / `ReadResult` | `deepagents.backends.protocol`（`encoding_fallback` 引用） | 匹配片段 / 读取内容 | 编码回退时的读写结果替身 |
| `IntegrationManifest` | `mcp/client_manager.py` 构造入参 | MCP server 清单（server_id、传输配置等） | 驱动 `_build_client_config` 生成 `MultiServerMCPClient` 配置 |
| `SkillCatalog` | `skills/catalog_loader.py` | 技能条目集合（名称/描述/路径/工具绑定） | 技能索引，供 `DeepAgentSkillLoader` 装载；解析异常派生自 `AgentBusinessError` |

## 备注
- **不可变优先**：`DeepWorkerSpec` 为 `frozen` 模型，运行期需要变配置时应构造新 spec，而非改字段——这与其被 factory/runner 复用、参与缓存与观测维度的设计一致。
- **类型契约优先于类**：`BackendProfile` 是 `Literal`、多数扩展点是 `Protocol`，替换实现不需要继承，只需结构匹配（鸭子类型）。
- **默认值即安全默认**：`enable_shell=False`、`backend_profile="ephemeral"`、`DEFAULT_DENIED_PATTERNS` 内置敏感文件黑名单——新增字段时应延续「默认可安全运行」的取向。
