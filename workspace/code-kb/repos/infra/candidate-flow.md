---
title: infra 已识别流程清单
type: candidate
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/__init__.py
  - sources/infra/README.md
  - sources/infra/SPEC.md
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/subagents.py
  - sources/infra/deepagent/middlewares/registry.py
  - sources/infra/deepagent/middlewares/bridge.py
  - sources/infra/deepagent/middlewares/context_window.py
  - sources/infra/deepagent/middlewares/telemetry.py
  - sources/infra/deepagent/middlewares/tool_sanitizer.py
  - sources/infra/llm/adapters.py
  - sources/infra/llm/protocols.py
  - sources/infra/llm/registry.py
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/strategies/
  - sources/infra/sanitization_pipeline.py
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/tools/git_tools.py
  - sources/infra/tools/memory_tools.py
  - sources/infra/tools/think_tools.py
  - sources/infra/skills/catalog_loader.py
  - sources/infra/skills/skill_loader.py
  - sources/infra/mcp/client_manager.py
  - sources/infra/mcp/tool_provider.py
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/encoding_fallback.py
  - sources/infra/observability/core.py
  - sources/infra/observability/legacy_context.py
  - sources/infra/event_bus/bus.py
  - sources/infra/event_bus/schemas.py
  - sources/infra/exceptions.py
  - sources/infra/registry_exception_mapper.py
  - sources/infra/default_exception_specs.py
  - sources/infra/vector/local_embedder.py
  - sources/infra/vector/qdrant_store.py
  - sources/infra/quality_evaluator.py
confidence: medium
status: active
---

# infra 已识别流程清单

> 全量流程追踪清单。发现先于深挖：本表尽可能枚举仓库内**所有**可识别的业务流程（不止于地形扫描命中的入口），再排定深度分析顺序。
> 本页是 `deep-dive` stage 的**唯一追踪表**：`流程名` 列将直接作为 `repos/infra/flows/{流程名}/` 的目录名，**命名须稳定、可复用、不得随意改名**。

本仓库性质提醒：`infra` 是 Python **库门面（library facade）**，不对外暴露 HTTP/RPC/CLI 入口。因此"流程入口"一律指**公共 API 符号**（工厂方法、包装类、可调用函数）而非网络端点。所有入口证据以 `sources/infra/path.py:Symbol()` 形式给出。

## 一、状态与会话图例

| 状态值 | 含义 |
|---|---|
| `未深挖` | 仅识别到入口与职责，未产出 `flows/{topic}/` 深挖页（**本页全部条目初始状态**） |
| `深挖中` | 已开始 `flows/{topic}/` 但主链/分支未闭合 |
| `已深挖` | `flows/{topic}/` 主链 + 分支 + 异常路径齐备，且回写链接闭合 |
| `已归并` | 经核实与另一流程同源，合并去向已注明（保留行以免目录名被复用冲突） |

**分析顺序语义**：`P0` 主干必经 → `P1` 模型层 → `P2` 能力供给 → `P3` 受控执行 → `P4` 横切治理 → `P5` 数据与工具面。同批次内按表中行序执行。

## 二、流程全量表（24 条）

### P0 · 主干必经（3 条）

| # | 流程名 | 入口 / 接口证据 | 简要说明 | 分析顺序 | 状态 |
|---|---|---|---|---|---|
| 1 | `子智能体运行时装配与执行主流程` | `sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()`；`sources/infra/deepagent/runner.py`；`sources/infra/__init__.py` | 全仓**唯一收敛点**：把 `DeepWorkerSpec` 编译为可运行 deep agent，并由 runner 懒加载驱动一次完整请求（含 `GraphInterrupt` 透传）。一切下游流程皆由本流程串起，必须最先深挖。 | P0-1 | 未深挖 |
| 2 | `中间件洋葱链组装与顺序治理流程` | `sources/infra/deepagent/subagents.py`；`sources/infra/deepagent/middlewares/__init__.py`；`sources/infra/deepagent/middlewares/registry.py` | 装配期按约定序把桥接/窗口/遥测/净化 + 灾备 + JSON 修复叠成洋葱链，剔除保留名并保证顺序敏感语义。决定所有中间件流程的相对时序。 | P0-2 | 未深挖 |
| 3 | `运行时配置到可执行规格的编译流程` | `sources/infra/deepagent/spec.py:DeepWorkerSpec`（frozen）；`sources/infra/deepagent/subagents.py`（AGENTS.md 占位符渲染） | 从声明式 frozen spec（模型/工具/技能/中间件/提示词族）经校验与占位符渲染，定型为可编译的图输入。配置漂移与缓存键问题在此暴露。 | P0-3 | 未深挖 |

### P1 · 模型层（5 条）

| # | 流程名 | 入口 / 接口证据 | 简要说明 | 分析顺序 | 状态 |
|---|---|---|---|---|---|
| 4 | `模型声明到ChatModel实例化流程` | `sources/infra/llm/registry.py`；`sources/infra/llm/adapters.py`；`sources/infra/llm/protocols.py`；`sources/infra/adapters.py`（顶层旧落点） | 把 spec 中的 provider/模型声明收敛为统一 chat / embedding 实例，隔离各家 SDK 差异。注意 `adapters.py` 存在**顶层与 `llm/` 双落点**，需核实哪份为准。 | P1-1 | 未深挖 |
| 5 | `模型灾备切换流程` | `sources/infra/deepagent/middlewares/registry.py`；`sources/infra/llm/strategies/` | 瞬态 400 类错误**原地重发**→重试耗尽切 `backup_model`→最终失败上交统一异常映射；`GraphInterrupt` 严格透传不得吞。**已识别状态机**（PRIMARY→RETRYING→FAILED_OVER/ESCALATED→DONE）。 | P1-2 | 未深挖 |
| 6 | `单次聊天调用韧性包装流程` | `sources/infra/llm/resilient_model.py:ResilientChatModel` | 在 chat 模型外层做装饰：有限重试 + 伪终止续推 + 接口透传。与中间件链**正交**（中间件管流程，包装管单次调用），需在深挖时明确两者边界不重叠。 | P1-3 | 未深挖 |
| 7 | `JSON结构化输出容错修复流程` | `sources/infra/deepagent/middlewares/registry.py`（JSON 修复中间件，**原 Step#1 记作 `local_json_healer`，当前源码树未见同名文件，待核**）；`sources/infra/sanitization_pipeline.py` | 在结构化输出解析边界做**语法层**容错（代码围栏剥离、尾逗号、引号、括号配平），失败给**显式信号**而不篡改语义。 | P1-4 | 未深挖 |
| 8 | `输入清洗与JSON修复管道执行流程` | `sources/infra/sanitization_pipeline.py` | 仓库级**单一清洗实现源**：纯函数有序步骤管线，被 runner 与 JSON 修复中间件共同复用，零第三方强依赖。判定"单步失败是否静默跳过"为关键待核点。 | P1-5 | 未深挖 |

### P2 · 能力供给（4 条）

| # | 流程名 | 入口 / 接口证据 | 简要说明 | 分析顺序 | 状态 |
|---|---|---|---|---|---|
| 9 | `工具自发现注册与按Agent裁剪流程` | `sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()`；`sources/infra/tools/think_tools.py` | 声明式注册 + 递归自发现 + `inspect.signature` 注入 + 按 agent 裁剪 + 与 MCP 供给同构收口。已落 `submodules/工具自发现注册/`，本条负责补齐"调用期"视角。 | P2-1 | 未深挖 |
| 10 | `技能目录加载与桥接流程` | `sources/infra/skills/catalog_loader.py`；`sources/infra/skills/skill_loader.py` | 从技能目录发现 SKILL.md 元数据、装载技能体并桥接为 agent 可消费形态（含路径/名称映射与缺失降级）。 | P2-2 | 未深挖 |
| 11 | `MCP客户端连接与工具供给流程` | `sources/infra/mcp/client_manager.py`；`sources/infra/mcp/tool_provider.py` | 外部 MCP server 的客户端生命周期（连接复用/池化）与工具描述转换，供给到与本地工具一致的注册契约。 | P2-3 | 未深挖 |
| 12 | `工具调用参数净化流程` | `sources/infra/deepagent/middlewares/tool_sanitizer.py`；`sources/infra/middlewares/deepagent_tool_sanitizer.py` | 工具调用请求参数在进入执行前的透传式净化/规范化（不改语义），与新代码既有双落点。 | P2-4 | 未深挖 |

### P3 · 受控执行（3 条）

| # | 流程名 | 入口 / 接口证据 | 简要说明 | 分析顺序 | 状态 |
|---|---|---|---|---|---|
| 13 | `受控文件读写流程` | `sources/infra/backends/filesystem.py:GuardedFilesystemBackend`；`sources/infra/backends/encoding_fallback.py` | `read/write/list` 三操作：先路径归一（`_strip_win_prefix`/`_resolve_path`）后守卫校验，出错**不抛穿**而回灌结构化错误给模型，编码多候选降级。 | P3-1 | 未深挖 |
| 14 | `本地沙箱受控命令执行流程` | `sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend`；`sources/infra/backends/permissions.py` | 受控 shell 执行：`stdin=DEVNULL`、超时熔断、输出截断、`chcp 65001` 编码修正、bash 可执行定位；错误回灌不抛穿。 | P3-2 | 未深挖 |
| 15 | `后端模式选择与工作区路径守卫流程` | `sources/infra/backends/factory.py:BackendFactory.create()`；`sources/infra/backends/permissions.py:WorkspacePathGuard` | 依三模式（具体判据待核）实例化文件系统/沙箱后端，并由 `WorkspacePathGuard` 做越界拦截。是 P3 两条流程的共同前置。 | P3-3 | 未深挖 |

### P4 · 横切治理（4 条）

| # | 流程名 | 入口 / 接口证据 | 简要说明 | 分析顺序 | 状态 |
|---|---|---|---|---|---|
| 16 | `上下文窗口折叠流程` | `sources/infra/deepagent/middlewares/context_window.py`；`sources/infra/middlewares/deepagent_context_window.py` | 消息序列逼近窗口硬限时按策略折叠历史，**不得丢失终止语义**与工具调用配对关系。 | P4-1 | 未深挖 |
| 17 | `运行时遥测与可观测性采集流程` | `sources/infra/observability/core.py`；`sources/infra/observability/legacy_context.py`；`sources/infra/deepagent/middlewares/telemetry.py`；`sources/infra/observability/metrics/`；`sources/infra/observability/sinks/` | `contextvars` 绑定 trace → 中间件逐次采集 → metrics/sinks 落盘，**脱敏先于落盘**。含 legacy 兼容上下文迁移路径。 | P4-2 | 未深挖 |
| 18 | `事件总线发布订阅流程` | `sources/infra/event_bus/bus.py`；`sources/infra/event_bus/schemas.py` | 进程内事件的发布/订阅与 schema 约束，为遥测与外部集成提供解耦出口（Step#1 曾漏项，本轮补入）。 | P4-3 | 未深挖 |
| 19 | `统一异常捕获与声明式映射流程` | `sources/infra/exceptions.py`；`sources/infra/registry_exception_mapper.py`；`sources/infra/default_exception_specs.py` | 全仓**异常单向归一**：领域异常 → 声明式规格表 → 对外失败上下文（`FailureContext`），中间层禁止私吞异常。异常规格表完整条目待核。 | P4-4 | 未深挖 |

### P5 · 数据面与工具面（5 条）

| # | 流程名 | 入口 / 接口证据 | 简要说明 | 分析顺序 | 状态 |
|---|---|---|---|---|---|
| 20 | `向量化与语义检索流程` | `sources/infra/vector/local_embedder.py`；`sources/infra/vector/qdrant_store.py` | 本地 embedding 生成 + Qdrant 向量库写入/检索，支撑记忆与知识召回（`vector/` 无 `__init__.py`，导入方式待核）。 | P5-1 | 未深挖 |
| 21 | `输出质量评估流程` | `sources/infra/quality_evaluator.py` | 对 agent 输出做质量打分/评估，供上层门禁或遥测上报复用。 | P5-2 | 未深挖 |
| 22 | `记忆持久化读写流程` | `sources/infra/tools/memory_tools.py`；`sources/infra/vector/qdrant_store.py` | 记忆类工具的写入/检索契约与持久化后端协同，与流程 20 共享向量存储。 | P5-3 | 未深挖 |
| 23 | `Git仓库操作流程` | `sources/infra/tools/git_tools.py` | 以工具形态暴露受控 Git 操作（状态/日志/差异），受 P3 沙箱与守卫约束。 | P5-4 | 未深挖 |
| 24 | `思考规划工具调用流程` | `sources/infra/tools/think_tools.py` | 无副作用深度思考/规划类工具的调用语义与返回契约。 | P5-5 | 未深挖 |

## 三、deep-dive 执行序（按批次推进）

| 批次 | 行号 | 批次目标 | 完成后可解锁 |
|---|---|---|---|
| B1 | 1 → 2 → 3 | 打通主干，建立"装配 → 组链 → 驱动"骨架 | 后续所有流程都能挂到主链上定位 |
| B2 | 4 → 5 → 6 → 7 → 8 | 模型层韧性闭环（实例化→灾备→包装→JSON 修复→清洗） | 可判定两处"重试/修复"是否职责重叠 |
| B3 | 9 → 10 → 11 → 12 | 能力供给三源合一（本地工具 / 技能 / MCP）+ 参数净化 | 可闭合 `submodules/工具自发现注册` 的调用期视角 |
| B4 | 13 → 14 → 15 | 受控执行与安全边界（**注意顺序：15 是 13/14 的前置，可先读 15**） | 可定稿三模式判据 |
| B5 | 16 → 17 → 18 → 19 | 横切治理（窗口/遥测/事件/异常） | 可补全异常规格表与脱敏链路 |
| B6 | 20 → 21 → 22 → 23 → 24 | 数据面与工具面 | 全量清单清零 |

## 四、召回自检（防过早收敛）

| 检查维度 | 本轮处置 |
|---|---|
| 入口枚举是否覆盖全部模块 | 已按 `__init__.py` 门面 + 12 模块逐个反查；Step#1 漏掉的 `event_bus/`、`llm/`、`vector/`、`quality_evaluator.py` 本轮补入（对应行 4/18/20/21/22） |
| 同质分支是否合并 | 中间件存在**双落点**（`deepagent/middlewares/*` 与 `middlewares/deepagent_*`），已在行 12/16/17 证据列同时标注两处，深挖时需判定"新旧并存"还是"转发壳" |
| 是否只停在业务表面 | 已从"模块 → 可执行流程"下沉一层：每个模块至少产出一条**动作型**流程（如"清洗管道"独立成行 8，而非并入中间件） |
| 未识别/暂缺 | 未见 CLI / HTTP / 定时任务类入口，故无"命令行流程""服务启动流程"条目；若后续发现须新增行而非改写既有行 |

## 五、待核项（深挖时优先证伪）

1. **行 5/7 源码落点**：`model_failover` 与 `local_json_healer` 在 `/sources/infra/deepagent/middlewares/` 下**未见同名文件**，逻辑疑收敛于 `registry.py`。若确认，行名保留、证据改为 `registry.py`。
2. **行 4 双落点**：`sources/infra/adapters.py` 与 `sources/infra/llm/adapters.py` 并存，需确认哪份为活跃实现（疑前者为兼容转发）。
3. **行 15 三模式判据**：`BackendFactory.create()` 的具体分支条件未逐行核对。
4. **行 5 重试上限与切备用后的持久策略**、**行 6 伪终止判据**、**行 8 单步失败是否静默跳过** —— 三处语义级待核。
5. **行 20 导入方式**：`vector/` 缺 `__init__.py`，需确认命名空间包可用性。

## 六、路由

- 上游：[[repos/infra/overview]]（仓库定位与职责边界）、[[repos/infra/architecture]]（逻辑分层与路由链）
- 模块级：[[repos/infra/submodules/运行时配置规范/overview]]、[[repos/infra/submodules/子智能体装配与中间件链/overview]]、[[repos/infra/submodules/运行时工厂与执行器/overview]]、[[repos/infra/submodules/受控文件系统后端/overview]]、[[repos/infra/submodules/本地沙箱与权限守卫/overview]]、[[repos/infra/submodules/横切治理中间件/overview]]、[[repos/infra/submodules/工具自发现注册/overview]]
- 下游：`repos/infra/flows/{流程名}/`（deep-dive 产出，按上表流程名建目录）、[[repos/infra/api-surface]]、[[repos/infra/api-depend]]、[[repos/infra/data-models]]、[[repos/infra/repo-usecases]]
- 契约：本页为 deep-dive 唯一追踪表；状态列由 deep-dive 回写，其他 stage 只读不改。
