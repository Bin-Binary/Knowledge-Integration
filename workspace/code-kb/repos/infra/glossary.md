---
title: infra 术语表
type: glossary
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/SPEC.md
  - sources/infra/__init__.py
  - sources/infra/backends/permissions.py:PathAccessRule
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES
  - sources/infra/backends/permissions.py:DEFAULT_DENIED_PATTERNS
  - sources/infra/exceptions.py:AgentBusinessError
  - sources/infra/deepagent/middlewares/registry.py
  - sources/infra/mcp/client_manager.py
confidence: medium
status: active
---

# infra 术语表 (Glossary)

> 本页是 `infra` 仓内的**术语 → 出处 → 关联页**索引。仓内命名存在多处「同一概念两种叫法」（如 `deepagent_bridge` ↔ `middlewares/bridge.py`），本页做规范化收口。术语本身不带业务语义，具体行为见 `[[repos/infra/usecases/装配并执行受控子智能体]]` 等场景页。

## 结论先行

1. `infra` 的术语体系围绕 **四个同心层**：后端能力（`backends/`）→ 运行时装配（`deepagent/`）→ 治理中间件（`deepagent/middlewares/`）→ 能力供给（`tools/` `skills/` `mcp/` `vector/`）。
2. **最容易踩坑的术语对**是 `BackendProfile`（字符串枚举）与 `BackendProtocol`（DeepAgents 接口）——前者是本仓的配置面，后者是外部框架的契约面，二者不可混称。
3. SPEC.md 中出现的若干文件名（`deepagent_runtime.py`、`deepagent_bridge.py`、`model_failover.py`、`local_json_healer.py`）是**设计期名称**，实际实现已收敛到 `deepagent/` 子包与 `llm/` 子包，检索时必须用实际文件名。

## 一、后端与权限术语

| 术语 | 含义 | 出处 | 关联页 |
|---|---|---|---|
| `BackendProfile` | 后端档位字符串枚举，决定装配哪一种文件系统/沙箱后端；取值 `ephemeral` / `wiki_restricted` / `local_sandbox` / `composite` | `sources/infra/backends/factory.py` | `[[repos/infra/usecases/受控文件与Shell命令执行]]` |
| `ephemeral` | 纯内存后端（DeepAgents `StateBackend`），零宿主机磁盘副作用，无 `execute` 能力 | `sources/infra/backends/factory.py:BackendFactory` | 同上 |
| `wiki_restricted` | 三阶段知识库受限后端：`debug/` 可写，`gold/` `release/` 强制只读 | `sources/infra/backends/filesystem.py` + `permissions.py` | `[[repos/infra/usecases/受控文件与Shell命令执行]]` |
| `local_sandbox` | 受控本地 Shell 沙箱后端，含跨平台 Bash 探测、超时熔断与输出截断 | `sources/infra/backends/sandbox.py` | `[[repos/infra/usecases/受控文件与Shell命令执行]]` |
| `composite` | 多挂载点虚拟文件系统：同会话内把 `/repo` `/wiki` `/scratch` 挂到统一虚拟根，各自独立权限策略 | `sources/infra/backends/factory.py` | `[[repos/infra/usecases/受控文件与Shell命令执行]]` |
| `PathAccessRule` | 声明式路径访问规则（`pattern` + `operations` + `mode` + `reason`），冻结 dataclass | `sources/infra/backends/permissions.py:PathAccessRule` | `[[repos/infra/data-models]]` |
| `WIKI_THREE_STAGE_RULES` | 预置规则常量：对 `gold/*` `gold/**` `release/*` `release/**` 的 `write`/`edit` 一律 deny | `sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES` | `[[repos/infra/data-models]]` |
| `DEFAULT_DENIED_PATTERNS` | 全局敏感文件黑名单：`.env` `.env.*` `*.pem` `*.key` `*.p12` `*.pfx` `.git/*` `.git/**` | `sources/infra/backends/permissions.py:DEFAULT_DENIED_PATTERNS` | `[[repos/infra/data-models]]` |
| `WorkspacePathGuard` | 路径守卫：`allowed_roots` 白名单 + 黑名单 + 自定义规则三重校验，越权抛 `PermissionError` | `sources/infra/backends/permissions.py:WorkspacePathGuard` | `[[repos/infra/usecases/受控文件与Shell命令执行]]` |
| `FileOperation` | 文件操作类型字面量：`read` / `write` / `edit` / `list` / `search` | `sources/infra/backends/permissions.py:FileOperation` | `[[repos/infra/data-models]]` |
| `GuardedFilesystemBackend` / `GuardedLocalSandboxBackend` | 在 DeepAgents 原生后端外套一层 `WorkspacePathGuard` 的守卫包装类 | `sources/infra/backends/filesystem.py`、`sources/infra/backends/sandbox.py` | `[[repos/infra/api-surface]]` |

## 二、运行时与中间件术语

| 术语 | 含义 | 出处 | 关联页 |
|---|---|---|---|
| `DeepWorkerSpec` | 不可变（`frozen=True`）Worker 配置模型，是运行时装配的**唯一输入契约** | `sources/infra/deepagent/spec.py:DeepWorkerSpec` | `[[repos/infra/data-models]]` |
| `DeepAgentWorkerRunner` | 同步构造 + 首次调用懒编译缓存的执行门面 | `sources/infra/deepagent/runner.py:DeepAgentWorkerRunner` | `[[repos/infra/usecases/装配并执行受控子智能体]]` |
| `DeepAgentRuntimeFactory` | 底层工厂：调 `create_deep_agent` 并把后端/中间件/工具/技能装成一张图 | `sources/infra/deepagent/factory.py` | `[[repos/infra/usecases/装配并执行受控子智能体]]` |
| `AgentMiddleware` | LangChain 侧中间件协议；本仓所有治理能力（清洗/容灾/遥测/折叠/异常映射）均以此形态挂载 | `sources/infra/deepagent/middlewares/__init__.py` | `[[repos/infra/usecases/编排中间件洋葱链]]` |
| 「洋葱链」(onion chain) | 中间件按序包裹模型调用的结构；**顺序即语义**，错序不报错但行为失真 | `sources/infra/deepagent/middlewares/registry.py` | `[[repos/infra/usecases/编排中间件洋葱链]]` |
| 中间件注册表 | 集中声明中间件装配顺序的注册入口 | `sources/infra/deepagent/middlewares/registry.py` | `[[repos/infra/usecases/编排中间件洋葱链]]` |
| `internal_subagents` | SPEC 定义的**演进特性**：配置只读 `code_explorer` 子智能体，主 Worker 经原生 `task()` 并行派发隔离上下文深挖 | `sources/infra/SPEC.md`（§3.3） | `[[repos/infra/usecases/装配并执行受控子智能体]]` |
| `memory_files` | SPEC 定义的**演进特性**：挂载 `/memories/AGENTS.md` 持久化运行经验（工具偏好/构建规约），与业务知识库严格分层 | `sources/infra/SPEC.md`（§3.3） | `[[repos/infra/usecases/向量检索记忆与质量评估]]` |
| `recursion_limit` | 图递归上限，`DeepWorkerSpec` 字段；`SkillExecutorAgent` 放宽至 120 | `sources/infra/deepagent/spec.py` | `[[repos/infra/data-models]]` |
| `GraphInterrupt` | LangGraph 人工审批控制流异常；是**异常归一链中唯一允许透传**的例外 | `sources/infra/deepagent/middlewares/bridge.py` | `[[repos/infra/usecases/统一异常捕获与映射]]` |

## 三、模型与容错术语

| 术语 | 含义 | 出处 | 关联页 |
|---|---|---|---|
| `ResilientModel`（韧性模型） | 包在真实 `BaseChatModel` 外的一层装饰，负责单次调用的重试/降级 | `sources/infra/llm/resilient_model.py` | `[[repos/infra/usecases/模型实例化与灾备切换]]` |
| `LangChainStructuredAdapter` | 结构化输出适配器（`with_structured_output` 语义），失败统一抛 `StructuredOutputError` | `sources/infra/llm/adapters.py:LangChainStructuredAdapter` | `[[repos/infra/api-surface]]` |
| `HybridLangChainAdapter` | 混合适配器，是洋葱链最内层的落点，也是 `extract_chat_models` 的解包终点 | `sources/infra/llm/adapters.py:HybridLangChainAdapter` | `[[repos/infra/usecases/编排中间件洋葱链]]` |
| `extract_chat_models` | 从中间件洋葱链中**无损解包**主备 `BaseChatModel`，使上层无需感知容灾装配 | `sources/infra/deepagent/factory.py:extract_chat_models` | `[[repos/infra/api-surface]]` |
| L1 / L2 容灾 | L1 = 零成本本地修复（JSON 语法层）；L2 = 主备大模型透明切换 | `sources/infra/llm/strategies/output_healers.py`、`sources/infra/llm/strategies/backup_failover.py` | `[[repos/infra/usecases/结构化输出容错与输入清洗]]` |
| `InputSanitizationPipeline` | 输入清洗单一实现源（纯函数管线），被 runner 与 JSON 修复中间件共同复用 | `sources/infra/sanitization_pipeline.py` | `[[repos/infra/usecases/结构化输出容错与输入清洗]]` |
| `RegistryExceptionMapper` | 声明式异常映射引擎，`__call__` 输出不可变 `FailureContext` | `sources/infra/default_exception_specs.py` | `[[repos/infra/usecases/统一异常捕获与映射]]` |
| `FailureContext` | 异常归一后的不可变故障上下文（trace_id + failed_stage + 分类元数据） | `sources/infra/default_exception_specs.py` | `[[repos/infra/data-models]]` |
| ClassifiableErrorProtocol | 异常可分类协议；`AgentBusinessError` **天然满足**，无需显式继承 | `sources/infra/exceptions.py:AgentBusinessError` | `[[repos/infra/data-models]]` |
| 「点分错误码」 | 本仓错误码统一风格 `域.子域_错误`，如 `intent.low_confidence`、`output.format_error`、`model.rate_limited` | `sources/infra/exceptions.py` | `[[repos/infra/data-models]]` |

## 四、能力供给术语

| 术语 | 含义 | 出处 | 关联页 |
|---|---|---|---|
| `ToolProvider` | 工具供给协议，实现类须带 `priority` 与 `name` 前缀；聚合去重靠它 | `sources/infra/tools/registry.py` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` |
| `AggregatedToolRegistry` | 聚合工具注册中心：把本地工具 / 技能脚本 / MCP 三来源收口成单一工具表 | `sources/infra/tools/registry.py` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` |
| `ToolProviderCatalog` | Provider 目录与反射 DI 注入入口 | `sources/infra/tools/registry.py` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` |
| priority 分级 | 本仓约定：领域增强工具 = 20，MCP 工具 = 30（越小越优先） | `sources/infra/tools/registry.py`、`sources/infra/mcp/tool_provider.py` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` |
| 原生保留工具 | DeepAgents 自带工具名白名单：`ls` `read_file` `write_file` `edit_file` `glob` `grep` `execute` `task` `write_todos`；装配时会过滤同名的本仓工具 | `sources/infra/deepagent/factory.py` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` |
| `SkillCatalog` | 技能目录：权限隔离 + 目录解析的核心 | `sources/infra/skills/catalog_loader.py:SkillCatalog` | `[[repos/infra/submodules/技能目录加载与桥接/overview]]` |
| `DeepAgentSkillLoader` | 把过滤后的技能目录输出给 `create_deep_agent(skills=...)`，由原生 `SkillsMiddleware` 按需加载 | `sources/infra/skills/skill_loader.py:DeepAgentSkillLoader` | `[[repos/infra/submodules/技能目录加载与桥接/overview]]` |
| `skill__read_doc` | 技能深层子文档查阅工具（读 `pipelines/`、`references/` 等） | `sources/infra/skills/tool_provider.py` | `[[repos/infra/usecases/工具技能与MCP能力供给]]` |
| `<skill>__<script>` | 受控技能脚本工具命名约定，含 `--kb-root` 自动注入与 300s 超时 | `sources/infra/skills/script_tool_factory.py` | `[[repos/infra/usecases/受控文件与Shell命令执行]]` |
| `McpClientManager` | MCP 连接池：`stdio` / `sse` / `streamable_http` 三传输 + 单点降级 | `sources/infra/mcp/client_manager.py:McpClientManager` | `[[repos/infra/submodules/MCP连接池/overview]]` |
| `MultiServerMCPClient` | 第三方 `langchain_mcp_adapters` 提供的多服务器客户端，本仓在其上包连接池 | `sources/infra/mcp/client_manager.py` | `[[repos/infra/api-depend]]` |
| `--kb-root` | 知识库根目录注入参数，技能脚本与 CLI 共享的路径约定 | `sources/infra/skills/script_tool_factory.py` | `[[repos/infra/glossary]]` |

## 五、数据与评估术语

| 术语 | 含义 | 出处 | 关联页 |
|---|---|---|---|
| `bge-small-zh-v1.5` / `bge-m3` | 本地嵌入模型（`SentenceTransformer` 加载），默认离线可用 | `sources/infra/vector/local_embedder.py` | `[[repos/infra/submodules/向量存储与质量评估/overview]]` |
| Qdrant | 向量数据库；本仓适配器同时支持本地 `path=` 持久化与 `url=` 远程模式 | `sources/infra/vector/qdrant_store.py` | `[[repos/infra/api-depend]]` |
| L1 快筛 / L2 语义评分 | 质量评估两级：L1 零 Token 规则快筛，L2 走语义评分 | `sources/infra/quality_evaluator.py` | `[[repos/infra/usecases/向量检索记忆与质量评估]]` |
| 「脱敏先于落盘」 | 可观测性硬约束：日志/遥测先脱敏再写出，不依赖下游兜底 | `sources/infra/observability.py` | `[[repos/infra/usecases/遥测采集与事件总线发布]]` |
| `bind_observability_context` / `reset_observability_context` | `contextvars` 方式的 trace 上下文绑定/复位对 | `sources/infra/observability.py:bind_observability_context` | `[[repos/infra/api-surface]]` |
| `emit_component_status` | 组件状态遥测发射（SSE 侧消费），中间件在工具调用前后触发 | `sources/infra/observability.py:emit_component_status` | `[[repos/infra/usecases/遥测采集与事件总线发布]]` |

## 六、易混淆对照（高频误读）

| 易混项 A | 易混项 B | 差别 |
|---|---|---|
| `BackendProfile`（本仓配置枚举） | `BackendProtocol`（DeepAgents 接口） | 一个是「选哪个」，一个是「必须实现什么」 |
| `deepagent_bridge.py`（SPEC 设计名） | `deepagent/middlewares/bridge.py`（实现落点） | 设计文档与代码路径不一致，检索须用后者 |
| `model_failover.py` / `local_json_healer.py`（SPEC 设计名） | `llm/resilient_model.py` + `llm/strategies/backup_failover.py` / `output_healers.py`（实现落点） | 单文件被拆成策略子包，**不存在同名文件** |
| `deepagent_runtime.py`（SPEC 设计名） | `deepagent/{spec,runner,factory,subagents}.py`（实现落点） | 单文件被拆成 4 文件子包 |
| `observability.py`（单文件） | `observability/`（若存在同名包） | 双形态并存，**活跃落点须以导入链为准**（低置信，见下） |
| `infra/tools/builtin_tools.py`（已废弃） | `infra/backends/`（替代者） | SPEC 明确废弃前者 |

## 低置信点 / 待核

- **[标签:模糊待澄清]** `observability.py` 与 `observability/` 若同时存在，术语表只能给出「双形态」表述，真实活跃落点需以 `sources/infra/__init__.py` 的导入为目标反查，本页未逐行确认。
- **[标签:模糊待澄清]** `infra/vector/` 是否带 `__init__.py` 未确认，因此 `bge-*` 与 Qdrant 术语的**导入可用性**（`from infra.vector...` 是否成立）存疑；`__init__.py` 的 `__all__` 中确实没有 vector 相关导出。
- **[标签:需进一步拆解]** `internal_subagents` / `memory_files` / `composite` 在 SPEC.md 中标注为 Phase 2/3「待实施」，术语表按**设计契约**收录，不代表运行时已生效。

## 相关页面

- 结构总览：`[[repos/infra/overview]]`、`[[repos/infra/architecture]]`
- 流程清单：`[[repos/infra/candidate-flow]]`
- 接口面：`[[repos/infra/api-surface]]`；外部依赖：`[[repos/infra/api-depend]]`；数据结构：`[[repos/infra/data-models]]`
- 场景入口：`[[repos/infra/usecases/装配并执行受控子智能体]]`、`[[repos/infra/usecases/编排中间件洋葱链]]`、`[[repos/infra/usecases/受控文件与Shell命令执行]]`、`[[repos/infra/usecases/工具技能与MCP能力供给]]`
