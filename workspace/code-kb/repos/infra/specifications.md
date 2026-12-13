---
title: infra 规格与可配置项
type: specifications
created: 2026-06-12
updated: 2026-06-12
repo: infra
sources:
  - sources/infra/SPEC.md
  - sources/infra/README.md
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES
  - sources/infra/skills/script_tool_factory.py
  - sources/infra/tools/registry.py:ToolProviderCatalog.register_provider()
  - sources/infra/deepagent/subagents.py:build_worker_middlewares()
confidence: high
status: active
tags:
  - code-kb
---

# infra 规格与可配置项

> **结论先行**：`infra` 的全部外部可调面收敛为**一个不可变规范对象 `DeepWorkerSpec`（15 个字段）+ 4 种后端 profile + 3 类优先级数字 + 2 个进程级环境变量**。没有 YAML/DB 配置中心，也没有热更新通道——配置在 `DeepWorkerRunner` 首次编译图时**一次性冻结并缓存**，此后只有「灾备切换」和「懒编译重建」两种运行期状态迁移，不存在配置回滚语义。这决定了所有取值变更都必须走「改代码 → 重新装配 Worker」路径，见 [[repos/infra/constraints#五、规格约束]]。

---

## 1. 配置载体总览

| 载体 | 形式 | 生效时机 | 是否可热更新 | 来源 |
| :--- | :--- | :--- | :--- | :--- |
| `DeepWorkerSpec` | 冻结 Pydantic 模型（`frozen=True`） | `DeepAgentWorkerRunner` 首次 `run()` 时懒编译缓存 | ❌ 否 | `sources/infra/deepagent/spec.py:DeepWorkerSpec` |
| `BackendProfile` | 字符串枚举常量 | `BackendFactory.create(profile=...)` 调用时 | ❌ 否 | `sources/infra/backends/factory.py:BackendFactory.create()` |
| `PathAccessRule` / `WIKI_THREE_STAGE_RULES` | 声明式路径规则元组 | 后端实例化时装配进 `WorkspacePathGuard` | ❌ 否 | `sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES` |
| Provider `priority` | 类装饰器整型参数 | `AggregatedToolRegistry.build_from_catalog()` 包扫描时 | ❌ 否 | `sources/infra/tools/registry.py:ToolProviderCatalog.register_provider()` |
| `ExceptionMappingSpec` | 声明式映射规则列表 | `RegistryExceptionMapper.register_specs()` 时 | ⚠️ 可运行时追加 | `sources/infra/default_exception_specs.py` |
| 技能权限 | 工作区 `integration.json` | `SkillCatalog` 扫描技能目录时 | ⚠️ 下次装载生效 | `sources/infra/skills/catalog_loader.py:SkillCatalog` |
| 进程环境变量 | `os.environ` | 包导入时 | ❌ 否 | `sources/infra/__init__.py` |

---

## 2. `DeepWorkerSpec` 全字段规格（可配置项主表）

| # | 字段 | 类型 | 默认值 | 取值域 / 说明 | 来源 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `worker_name` | `str` | 必填 | Worker 唯一标识，用于遥测命名空间前缀 | `deepagent/spec.py:DeepWorkerSpec` |
| 2 | `system_prompt` | `str` | 必填 | 系统提示词全文 | 同上 |
| 3 | `backend_profile` | `BackendProfile` | `"ephemeral"` | `ephemeral` / `wiki_restricted` / `local_sandbox`（`composite` 为规划态，见 §3.4） | 同上 |
| 4 | `workspace_root` | `Optional[str]` | `None` | 工作区物理根；`None` 时后端无根目录约束 | 同上 |
| 5 | `allowed_roots` | `Tuple[str, ...]` | `()` | 路径白名单；空元组 = 不放行任何越界写 | 同上 |
| 6 | `extra_path_rules` | `Tuple[PathAccessRule, ...]` | `()` | 调用方追加的声明式访问规则，叠加在内置规则之上 | 同上 |
| 7 | `mount_routes` | `Dict[str, Any]` | `{}` | 仅供 `composite` 多挂载点路由使用 | 同上 |
| 8 | `enable_shell` | `bool` | `False` | 是否解锁 `execute` 工具；`ephemeral` 后端即使为 `True` 也不提供 | 同上 |
| 9 | `shell_timeout_sec` | `float` | `60.0` | 单条 Shell 命令超时熔断阈值（秒） | 同上 |
| 10 | `skills_dirs` | `Tuple[str, ...]` | `()` | 技能目录列表，交给 `DeepAgentSkillLoader` 权限过滤后桥接原生 `SkillsMiddleware` | 同上 |
| 11 | `memory_files` | `Tuple[str, ...]` | `()` | 跨会话运行经验记忆文件（典型 `/memories/AGENTS.md`）；SPEC 标注为**演进特性** | 同上 |
| 12 | `internal_subagents` | `Tuple[Dict[str, Any], ...]` | `()` | 上下文隔离子智能体声明；SPEC 标注为**演进特性** | 同上 |
| 13 | `local_interrupt_on` | `Dict[str, Any]` | `{}` | 透传 LangGraph 局部中断点声明 | 同上 |
| 14 | `enable_telemetry` | `bool` | `True` | 是否挂载遥测中间件并发射心跳 | 同上 |
| 15 | `recursion_limit` | `int` | `80` | 图递归上限；`SkillExecutorAgent` 场景实测配置为 `120` | `sources/infra/SPEC.md` §4.2 |
| 16 | `enable_in_task_compaction` | `bool` | 未在规范正文给出默认值 | 内层滑动窗口折叠开关 | `sources/infra/README.md` §2 |
| 17 | `in_task_keep_recent` | `int` | 示例值 `12` | 折叠时保留的最近轨迹条数 | `sources/infra/README.md` §使用指南 |

> [!warning] 字段数口径差异（待核）
> `SPEC.md` §3.3 列出的 `DeepWorkerSpec` 代码块含 **15** 个字段，`README.md` §2 额外提及 `enable_in_task_compaction` 与 `in_task_keep_recent` 两个内层滑动窗口开关，故实际字段数 ≥ 17。两处**均为文档证据，未逐行核对 `deepagent/spec.py` 实体**——本页按「SPEC 15 + README 补 2」并列呈现，不合并、不推断默认值。`[标签:模糊待澄清]`

---

## 3. 后端 profile 规格

### 3.1 `ephemeral`（纯内存临时态）

| 项 | 规格 | 来源 |
| :--- | :--- | :--- |
| 实现 | `StateBackend()` | `backends/factory.py:BackendFactory.create()` |
| 持久性 | 单次会话内存态，任务结束即销毁 | `SPEC.md` §3.1 |
| 宿主机副作用 | 零磁盘写入 | 同上 |
| `execute` 工具 | **不提供**（与 `enable_shell` 无关） | 同上 |
| 典型使用方 | `McpToolAgent`（`ephemeral` + `enable_shell=False`） | `SPEC.md` §4.2 |

### 3.2 `wiki_restricted`（三阶段知识库只读保护）

| 项 | 规格 | 来源 |
| :--- | :--- | :--- |
| 实现 | `GuardedFilesystemBackend(root_dir="data/llm_wiki", virtual_mode=True)` + `WIKI_THREE_STAGE_RULES` | `SPEC.md` §3.1 |
| `/debug/**` | 允许 `read` / `write` / `edit` / `glob` / `grep` | `backends/permissions.py:WIKI_THREE_STAGE_RULES` |
| `/gold/**`、`/release/**` | **强制只读**（`write` / `edit` 返回 `[SECURITY]` 拒绝） | 同上 |
| 典型使用方 | `components/internal_knowledge` 知识治理链路 | `SPEC.md` §1.2 |

### 3.3 `local_sandbox`（受控 Shell + 文件系统）

| 项 | 规格 | 来源 |
| :--- | :--- | :--- |
| 实现 | `GuardedLocalSandboxBackend`（`SandboxBackendProtocol`） | `backends/sandbox.py` |
| Shell 探测 | 跨平台 bash 动态查找，Windows 下探 Git Bash | `README.md` §2 |
| 代码页 | Windows 强制 `chcp 65001`，并注入 `PYTHONIOENCODING="utf-8"` | 同上 |
| 挂起防护 | `stdin=DEVNULL` | 同上 |
| 超时熔断 | 单命令默认 `60s`（`shell_timeout_sec`） | `SPEC.md` §3.1 / `deepagent/spec.py` |
| 输出截断 | `24,000` 字符 | `SPEC.md` §3.1 |
| 反退化拦截 | 超长命令夹带 `python -c open()` / `Set-Content` 等写文件行为 → `[TOOL_POLICY]` 拦截 | `SPEC.md` §6.3 |
| 典型使用方 | `LocalSandboxAgent`、`SkillExecutorAgent` | `SPEC.md` §4.2 |

### 3.4 `composite`（多挂载点虚拟文件系统，规划态）

| 挂载点 | 后端 | 权限 | 来源 |
| :--- | :--- | :--- | :--- |
| `/repo/**` | 只读源码仓后端 | 全局拒绝 `write` / `edit`（防误改被分析仓） | `SPEC.md` §3.1 |
| `/wiki/**` | `wiki_restricted` | `debug/` 可写，`gold/`+`release/` 只读 | 同上 |
| `/scratch/**` | `StateBackend()` | 纯内存草稿，任务结束销毁 | 同上 |

> [!note] `composite` 落地状态
> `SPEC.md` §5 明确标注 Phase 2（composite 多挂载隔离）为 **「待实施」**。故本 profile 属**设计规格**而非可运行规格，`BackendFactory` 是否已接受 `"composite"` 取值需以实体代码为准。`[标签:需进一步拆解]`

### 3.5 profile × 能力矩阵

| 能力 | `ephemeral` | `wiki_restricted` | `local_sandbox` | `composite`（规划） |
| :--- | :--- | :--- | :--- | :--- |
| 文件读 | ✅ | ✅（含 `gold`/`release`） | ✅ | ✅（按挂载点） |
| 文件写 | ✅（内存） | ⚠️ 仅 `/debug/**` | ✅（限白名单） | ⚠️ 按挂载点 |
| `execute` | ❌ | ❌ | ✅（`enable_shell=True`） | 按挂载点 |
| 磁盘持久化 | ❌ | ✅ | ✅ | ✅ |
| 落地状态 | 已实施 | 已实施 | 已实施 | 待实施 |

---

## 4. 路径访问规格（安全基线）

| 规则类别 | 具体取值 | 违反后果 | 来源 |
| :--- | :--- | :--- | :--- |
| 敏感文件黑名单 | `.env`、`.env.*`、`*.pem`、`*.key` | 结构化 `[SECURITY]` 拒绝 | `SPEC.md` §3.1 |
| 版本库目录 | `.git/**` | 同上 | 同上 |
| 根目录越界 | 越出 `allowed_roots` 的任意路径 | 同上 | `backends/permissions.py:WorkspacePathGuard` |
| 自定义规则 | `extra_path_rules` 声明的 `PathAccessRule` | 同上 | `deepagent/spec.py` |
| 三重校验顺序 | `allowed_roots` 白名单 → 全局黑名单 → 自定义 `PathAccessRule` | — | `README.md` §2 |

---

## 5. 特性开关（Feature Flags）

| 开关 | 默认 | 作用面 | 关闭时行为 | 性质 | 来源 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `enable_shell` | `False` | Worker 工具面 | 不注入 `execute`，纯文件态 Worker | 稳定 | `deepagent/spec.py` |
| `enable_telemetry` | `True` | 中间件链 | 不挂载遥测中间件，无轮次心跳 | 稳定 | 同上 |
| `enable_in_task_compaction` | 未给默认 | 上下文窗口中间件 | 单次任务内不做滑动窗口折叠，长任务直接顶到上下文上限 | 稳定 | `README.md` §2 |
| `internal_subagents` 非空 | `()` | 子智能体装配 | 主 Worker 无 `task()` 并行隔离能力 | **演进（Phase 3 待实施）** | `SPEC.md` §3.3/§5 |
| `memory_files` 非空 | `()` | 记忆挂载 | 无 `/memories/AGENTS.md` 跨会话运行经验 | **演进（Phase 3 待实施）** | 同上 |
| `is_verbose` | 未给默认 | 可观测性上下文 | 不输出 verbose 级诊断 | 稳定 | `README.md` §运行机制 |

---

## 6. 配置加载：初始化路径

```mermaid
flowchart TD
    A["DeepWorkerSpec(frozen)"] --> B["DeepAgentRuntimeFactory.build_worker()"]
    B --> C["BackendFactory.create(profile, workspace_root, allowed_roots, enable_shell, shell_timeout_sec)"]
    B --> D["AggregatedToolRegistry 聚合 + 过滤原生保留工具名"]
    B --> E["DeepAgentSkillLoader 解析 skills_dirs 并做权限过滤"]
    B --> F["加载并渲染 AGENTS.md（{{WORKSPACE_ROOT}} / {{OS_NAME}}）"]
    C --> G["create_deep_agent() 编译 LangGraph 图实例"]
    D --> G
    E --> G
    F --> G
    G --> H["DeepAgentWorkerRunner 首次 run() 懒编译并缓存"]
```

| 阶段 | 动作 | 关键约束 | 来源 |
| :--- | :--- | :--- | :--- |
| ① 包导入 | `infra/__init__.py` 注入 `PYTHONUTF8=1` | 全进程级，不可撤回 | `sources/infra/__init__.py` |
| ② Provider 扫描 | `AggregatedToolRegistry.build_from_catalog()` 递归扫描 `@register_provider`，按 `inspect.signature` 反射注入依赖 | `priority` 决定排序与覆盖 | `tools/registry.py` |
| ③ 工具过滤 | 剔除与原生保留工具同名的自定义工具 | 保留名集合：`ls` `read_file` `write_file` `edit_file` `glob` `grep` `execute` `task` `write_todos` | `SPEC.md` §3.4 |
| ④ 后端装配 | `BackendFactory.create()` 依 profile 分支 | profile 与 `enable_shell` 须组合合法（§3.5） | `backends/factory.py` |
| ⑤ 中间件编排 | 按洋葱顺序挂载 Guard → Telemetry → ContextWindow → ToolSanitizer → `ResilientChatModel` | **顺序敏感**，见 [[repos/infra/usecases/编排中间件洋葱链]] | `deepagent/subagents.py:build_worker_middlewares()` |
| ⑥ 图编译 | `create_deep_agent()` 产出 LangGraph 实例 | 编译期只执行一次 | `deepagent/factory.py` |

---

## 7. 配置恢复：唯一的两种运行期状态迁移

`infra` **没有配置热更新与配置回滚**。规范内只有两条「状态改变」路径：

### 7.1 模型主备灾备切换（运行期，不动配置）

| 触发 | 动作 | 是否修改 `DeepWorkerSpec` | 来源 |
| :--- | :--- | :--- | :--- |
| 主模型抛出 `DEFAULT_FAILOVER_EXCEPTIONS`（429 / 504 / 503 等） | `request.override(model=backup_model)` 切备用模型重跑 | ❌ 不改 | `SPEC.md` §3.2 |
| 网关瞬态 `400 BadRequestError`（如 `Unterminated string`） | **先**单轮原地重发 1 次，仍失败**再**切备用 | ❌ 不改 | `README.md` §1 |
| 主备双双失败 | 经 `RegistryExceptionMapper` → `FailureContext` → `DeepAgentExecutionError` → 主图 `recovery_node` | ❌ 不改 | `SPEC.md` §3.2 |

> 这是「韧性恢复」而非「配置恢复」：spec 全程冻结，`ResilientChatModel` 在最底层承接切换，因此主/子智能体零重复容灾代码。

### 7.2 懒编译缓存重建（进程级，需新建 Runner）

| 场景 | 行为 | 来源 |
| :--- | :--- | :--- |
| 首次 `run()` | 异步懒加载编译图并缓存复用 | `deepagent/runner.py:DeepAgentWorkerRunner` |
| 需要变更 `DeepWorkerSpec` 任一字段 | **必须构造新 Runner / 新 Spec**，旧缓存不失效 | 由上一条反向推得（缓存键不含配置变更钩子）`[标签:模糊待澄清]` |
| `ExceptionMappingSpec` 变更 | `register_specs()` 可在运行期追加，下一次 `map()` 即生效 | `registry_exception_mapper.py` |

> [!warning] 缓存失效语义未确证
> 「旧 Runner 的编译图缓存是否会在 `spec` 变更后失效」在 `SPEC.md` / `README.md` 中**均无描述**，本页按「`frozen` 模型 + 缓存复用」保守推断为**不失效**。若需运行时改配置，请确认 `runner.py` 是否提供重建入口。`[标签:模糊待澄清]`

---

## 8. 优先级数值规格（工具供给面）

| Provider | `priority` | 暴露工具示例 | 来源 |
| :--- | :--- | :--- | :--- |
| `BatchFileToolProvider` | `20` | `builtin__read_multiple_files` 等批量读写/检索 | `SPEC.md` §3.4 |
| `GitToolProvider` | `20` | `git__log` / `git__show_batch` / `git__status_diff` … 共 9 个 | `README.md` §5 |
| `SkillScriptToolProvider` | `20` | `<skill>__<script>`、`skill__read_doc` | `SPEC.md` §3.3 |
| `McpToolProvider` | `30` | 聚合远程 MCP 工具 | `SPEC.md` §1.2 |

| 子智能体注入工具白名单 | 取值 | 来源 |
| :--- | :--- | :--- |
| 只读增强工具 | `git__log`、`git__show_batch`、`git__status_diff`、`skill__read_doc` | `deepagent/subagents.py` |

> [!note] `priority` 的排序方向未在文档中显式说明（数值小者优先 or 大者优先）。上表仅记录事实取值，不推断语义。`[标签:模糊待澄清]`

---

## 9. 技能与 MCP 侧配置项

| 配置项 | 载体 | 取值 | 来源 |
| :--- | :--- | :--- | :--- |
| 技能权限域 | `integration.json` | `global` / `agents` 两级隔离 | `README.md` §6 |
| 通配开放 | `integration.json` | `*` = 自动开放全部技能 | 同上 |
| 技能元数据 | `*/SKILL.md` YAML Frontmatter | `name`、`description` | 同上 |
| MCP 传输协议 | 连接池配置 | `stdio` / `sse` / `streamable_http` | `README.md` §6 |
| MCP 单点故障 | — | 单服务失败降级跳过，不影响其他服务 | 同上 |
| 脚本执行超时 | `script_tool_factory.py` | `300s`（独立于 `shell_timeout_sec=60s`） | `SPEC.md` §3.3 |
| `--kb-root` 注入 | `script_tool_factory.py` | 自动注入，无需技能自行声明 | 同上 |
| 向量模型 | `vector/local_embedder.py` | `bge-small-zh-v1.5` / `bge-m3` | `SPEC.md` §2 |
| 向量距离 | `vector/qdrant_store.py` | `COSINE` | `README.md` §7 |

---

## 10. 环境变量规格

| 变量 | 取值 | 设置方 | 影响 | 来源 |
| :--- | :--- | :--- | :--- | :--- |
| `PYTHONUTF8` | `1` | `infra/__init__.py` 导入时 | 全进程 UTF-8 模式 | `README.md` §目录结构 |
| `PYTHONIOENCODING` | `utf-8` | `GuardedLocalSandboxBackend` | 子进程 stdout/stdin 编码 | `SPEC.md` §3.1 |
| Windows 代码页 | `65001` | 沙箱子进程执行 `chcp 65001` | 修中文乱码 | `README.md` §2 |

> [!note] 环境变量写入的**时机**（导入即写 vs 后端实例化时才写）与**是否覆盖既有值**，文档未给出；标 `confidence: medium` 项按「导入时注入」记录。`[标签:模糊待澄清]`

---

## 11. 证据缺口（本页未编造的部分）

| 缺口 | 影响章节 | 说明 |
| :--- | :--- | :--- |
| `DeepWorkerSpec` 实体字段未逐行核对 | §2 | 依 `SPEC.md` 代码块 + `README.md` 补述，字段数口径 15 vs ≥17 |
| `composite` 是否已进 `BackendFactory` | §3.4 | 文档自述 Phase 2 待实施 |
| 编译图缓存失效钩子 | §7.2 | 文档无描述 |
| `priority` 排序方向 | §8 | 文档仅给数值 |
| 环境变量写入时机/覆盖策略 | §10 | 文档无描述 |
| 无任何配置中心 / YAML / DB 配置表 | §1 | **本仓确认无此类载体**，非缺口 |

---

## 相关页面

- [[repos/infra/overview]] — 仓职责边界与「纯底层能力库」定位
- [[repos/infra/architecture]] — 四层隔离与模块装配全貌
- [[repos/infra/constraints]] — 本页每个取值范围背后的设计约束与变更检查单
- [[repos/infra/resource-analysis]] — 超时/截断/递归上限的量化开销分析
- [[repos/infra/human-interfaces]] — `integration.json`、`SKILL.md`、`AGENTS.md` 等人可编辑契约
- [[repos/infra/usecases/编排中间件洋葱链]] — 中间件挂载顺序这一「隐式配置」的执行语义
- [[repos/infra/usecases/模型实例化与灾备切换]] — §7.1 灾备恢复的完整链路
- [[repos/infra/usecases/受控文件与Shell命令执行]] — §3 后端 profile 的运行时行为
- [[repos/infra/usecases/工具技能与MCP能力供给]] — §8 优先级与 §9 技能/MCP 配置
- [[repos/infra/submodules/backends/overview]] — 后端工厂与权限守卫实现
- [[repos/infra/submodules/runtime/overview]] — `DeepWorkerSpec` 所属运行时子模块
