---
title: Langgraph 规格、配置与特性开关
type: specifications
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/config/agent_settings.json
  - repos/Langgraph/config/budget_policy.json
  - repos/Langgraph/config/task_type_catalog.json
  - repos/Langgraph/config/complexity_policy.json
  - repos/Langgraph/config/intent_catalog.json
  - repos/Langgraph/config/route_catalog.json
  - repos/Langgraph/config/integrationagent.json
  - repos/Langgraph/config/budget_key_config.py
  - repos/Langgraph/config/execution_budget.py
  - repos/Langgraph/config/persistence_budget.py
  - repos/Langgraph/config/system_config.py
  - repos/Langgraph/config/system_config.py:detect_project_root()
  - repos/Langgraph/config/business_config.py
  - repos/Langgraph/config/.env
  - repos/Langgraph/infra/budget/sources/wiki_card.py
  - repos/Langgraph/infra/budget/policy_compiler.py:main()
  - repos/Langgraph/infra/budget/resolution.py
  - repos/Langgraph/infra/budget/builder.py
  - repos/Langgraph/infra/deepagent/runner.py
  - repos/Langgraph/components/planning/dispatcher.py
  - repos/Langgraph/components/planning/relay_handler.py
  - repos/Langgraph/infra/tools/git_tools.py
  - repos/Langgraph/app/application.py
  - repos/Langgraph/app/container.py
  - repos/Langgraph/main.py:start_server()
confidence: medium
status: active
template_version: "2.0"
coverage: partial
last_verified: 2026-12-17
---

# Langgraph 规格、配置与特性开关

> 本仓可配置行为全景：**配置资产 = `config/` 下 6 个 JSON 目录/策略 + 5 个 py 加载器 + `.env`（受安全规则拒读）**；配置入口单一（`AGENT_CONFIG_PATH`，默认 `config/agent_settings.json`）；运行时行为由「**预算四级回退链 + 双相位细化 + 成熟度层白名单门禁**」三件套决定。
> 硬容量/性能数值不在本页重复，统一在 [[repos/Langgraph/constraints#4. 规格约束]] 维护；本页只记「参数本身 + 加载路径 + 开关默认态」。
> 模板词汇适配说明：本仓为纯 Python 服务（FastAPI + LangGraph），无板型/端口（FPUNI/CTP）概念 —— `作用范围` 列改用 **全局 / 任务级 / 会话级 / 步骤级 / 离线编译期**；`恢复层次` 列改用 **进程级 / 应用级 / 会话级 / 步骤级 / 用户级**；`默认值来源` 的 `product_spec` 用于本仓 JSON 配置资产（`config/*.json`）。所有表格「来源」列沿用本知识库统一口径 `repos/Langgraph/path[:func()]`（未取证到符号级的写文件级并标注）。

## 规格参数速查

| 规格类别 | 详见 | 关键项速查 |
|---|---|---|
| 容量上限与档位 | [[repos/Langgraph/constraints#4. 规格约束]] | `max_rounds` 8/10/16；`max_step_relays` 2/2/3；`max_replans` 0/2/3；`max_concurrency` 2/4/6 |
| 性能规格 | [[repos/Langgraph/constraints#4. 规格约束]] | LLM `timeout_seconds=15.0`、`max_retries=2`；`request_timeout_seconds=60.0`；git 本地 30s / 远程 120s；会话硬上限 12000s |
| 内存 / 递归 / 落盘预算 | [[repos/Langgraph/constraints#4. 规格约束]] | `max_context_bytes=49152`（48KB）；硬递归上限 64/96/192（`max_rounds × recursion_per_round`）；单步轮次上限 48（16×3） |

## 1. 可配置项

> 类别：`全局行为` = 运行期生效、改后行为变化；`规格参数(启动只读)` = 仅装配期读取、决定后端/路径；`特性开关` 仅速查，默认态与开关行为归 §3。

| 类别 | 配置项 | 默认值 | 默认值来源 | 取值范围 | 作用范围 | 下发范围 | 来源 | 关联 |
|---|---|---|---|---|---|---|---|---|
| 全局行为 | `recursion_per_round`（硬递归折算系数） | 4 | product_spec | 正整数（上界未取证） | 全局（每个 worker 棒） | `config/agent_settings.json` → `infra/deepagent/runner.py` 运行期读取并折算 `recursion_limit` | `config/agent_settings.json`、`config/execution_budget.py` | [[repos/Langgraph/constraints#3. 业务规则约束]] |
| 全局行为 | `max_step_relays`（单步滚动接力上限） | 3（预算种子）；`components/planning/dispatcher.py` 另有默认 8 | product_spec + hardcoded | `ge=0, le=64` | 步骤级 | 预算四级回退链解析结果注入 worker 与接力器 | `config/execution_budget.py`、`components/planning/dispatcher.py` | [[repos/Langgraph/constraints#4. 规格约束]] |
| 全局行为 | `max_rounds`（单棒轮次上限） | chitchat 8 / general_qa 10 / complex_plan 16 | product_spec | 非负整数（分档） | 步骤级 | `config/budget_policy.json` 种子按 `task_type × complexity` 定键下发 | `config/budget_policy.json` | [[repos/Langgraph/glossary]] |
| 全局行为 | `max_replans`（重规划上限） | 0 / 2 / 3 | product_spec | ≥0 | 任务级 | 同上，超限后计划不再调整 | `config/budget_policy.json`、`components/planning/dispatcher.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `max_concurrency`（同轮并行 step 上限） | 2 / 4 / 6 | product_spec | ≥0 | 任务级 | 同上，受 DAG 依赖链自动降并发 | `config/budget_policy.json` | [[repos/Langgraph/data-models]] |
| 全局行为 | `max_context_bytes`（上下文字节配额） | 49152 | product_spec | 字节数 | 会话级 | 上下文装配期逐轮校核，超限触发 offload/nudge | `config/budget_policy.json` | [[repos/Langgraph/data-models]] |
| 全局行为 | `max_probe_obs_chars`（探测观测截断） | 3000 | product_spec | 字符数 | 步骤级 | 相位 1 planner 探测观测回注截断 | `config/budget_policy.json` | [[repos/Langgraph/glossary]] |
| 全局行为 | `memory_recall_top_k`（记忆召回条数） | 5 | product_spec | 条数 | 每轮 RAG 上下文 | 装配期经 `app/container.py` 传入图中间件（**传参签名疑点见 constraints §3**） | `config/budget_policy.json`、`app/container.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `max_probe_rounds`（planner 探测轮次） | 4 | hardcoded | 轮次数 | 离线/规划期 | 出自 SPEC 文档 defaults 口径，**未在源码取证（低置信度）** | `docs/spec/Execution_Budget_And_Persistence_Alignment_Spec.md` | [[repos/Langgraph/glossary]] |
| 全局行为 | `policy_version`（预算种子版本） | v1 | product_spec | 字符串（随回编译递增） | 全局 | `policy_compiler --policy-version` 写入种子 JSON | `config/budget_policy.json`、`infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/glossary]] |
| 规格参数(启动只读) | `CheckpointConfig.backend` | `sqlite` | hardcoded | `memory` / `sqlite`（Literal 约束） | 全局 | 装配期一次性选定检查点 opener，运行期不可切换 | `config/persistence_budget.py` | [[repos/Langgraph/api-depend]] |
| 规格参数(启动只读) | `CheckpointConfig.sqlite_path` | `./data/checkpoints/agent_threads.sqlite` | hardcoded | 路径（相对项目根解析） | 全局 | `resolved_sqlite_path()` 解析绝对路径后落盘 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `GcConfig.cron` | `03:00` | hardcoded | `HH:MM`（格式校验器未取证） | 全局（每日回收归档） | 维护调度器按 cron 触发历史会话回收 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `GcConfig.on_startup` / `archive_path` | `True` / `./data/gc_archive/sessions.jsonl` | hardcoded | 布尔 / 路径 | 全局（启动期 + 归档落盘） | 启动阶段执行回收，归档按行追加 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `GcConfig.default_risk_profile` | `PARAMETRIC_DYNAMIC` | hardcoded | `IMMUNE_OR_STATIC` / `PARAMETRIC_DYNAMIC` / `HIGHLY_COMPRESSED` | 全局 | 决定回收/基线重注入的时效判定 | `config/persistence_budget.py` | [[repos/Langgraph/glossary]] |
| 全局行为 | `L3MemoryConfig.enabled` | 未取证（字段存在，字段级默认值未取证，低置信度） | — | 布尔 | 用户级 | 关闭即禁写用户级 L3 事实 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `L3MemoryConfig.root` / `salt` | `./data/user_memory` / `isomorphic-l3` | hardcoded | 路径 / 字符串 | 用户级 | `resolved_root()` 解析根；`salt` 参与目录名派生（换盐 = 换命名空间） | `config/persistence_budget.py` | [[repos/Langgraph/constraints#6. 安全约束]] |
| 全局行为 | `L3MemoryConfig.retention_days` | 180 | hardcoded | `1..3650` | 用户级 | 超期事实按月归档、不参与折叠 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `L3MemoryConfig.fold_cron` / `fold_on_startup` | `03:00` / `True` | hardcoded | `HH:MM` / 布尔 | 用户级 | 每日折叠 + 启动期折叠两条触发路径 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 全局行为 | `ServerConfig.port` / `workers` / `request_timeout_seconds` | 8000 / 未取证（域 1..64） / 60.0 | hardcoded | 端口 / `1..64` / 秒 | 全局 | uvicorn 监听与请求超时 | `config/system_config.py` | [[repos/Langgraph/api-surface]] |
| 全局行为 | `LLMProfileConfig.timeout_seconds` / `max_retries` | 15.0 / 2 | hardcoded | 秒 / `0..5` | 全局（每次 LLM 调用） | LLM 客户端按 profile 超时与重试 | `config/system_config.py:LLMProfileConfig` | [[repos/Langgraph/api-depend]] |
| 全局行为 | `IntegrationConfig.node_executable` | `node` | hardcoded | 可执行文件名 | 全局（外部工具链） | MCP/工具链场景以外部 Node 进程挂载 | `config/system_config.py:IntegrationConfig` | [[repos/Langgraph/api-depend]] |
| 全局行为 | git 工具输出截断阈值 | log 20（上限 100）/ show 4000（上限 20000）/ diff 12000 字符 | hardcoded | 整数上限见左 | 步骤级（工具返回） | `infra/tools/git_tools.py` 常量硬编码，无外部配置入口 | `infra/tools/git_tools.py` | [[repos/Langgraph/constraints#3. 业务规则约束]] |
| 全局行为 | `_REQUIRE_APPROVAL_FOR_PUSH` | `True` | hardcoded | 布尔 | 全局（git 工具） | push 前强制人工审批 | `infra/tools/git_tools.py` | [[repos/Langgraph/constraints#6. 安全约束]] |
| 特性开关 | 预算成熟度层 `DEFAULT_STAGES` / `--stages` | `("gold","release","debug")` | hardcoded | 目录名集合 | 离线编译期 | 仅从这三层读预算卡（详见 §3） | `infra/budget/sources/wiki_card.py` | [[repos/Langgraph/glossary]] |
| 特性开关 | 预算卡门禁 `--min-confidence` / `--min-sample-size` | 0.7 / 20 | hardcoded（argparse 默认） | 0~1 / ≥0 | 离线编译期 | 达标才升格为权威源（详见 §3） | `infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/glossary]] |

## 2. 配置加载

> 阶段名沿用模板的初始化阶段枚举作**类比映射**（进程启动≈LOAD_CONFIG、装配≈INITIAL、种子装载≈FETCH_DATA、启动期回收≈STARTUP、图编译≈KICKOFF）；`顺序` 列为按调用关系整理的推断次序，行级出处已给出，整体次序未逐点运行验证。

### 初始化阶段

| 阶段 | 加载内容 | 顺序 | 跨模块职责 | 来源 | 关联 |
|---|---|---|---|---|---|
| 进程启动（≈LOAD_CONFIG） | `AGENT_CONFIG_PATH` 定位配置文件（默认 `config/agent_settings.json`）；Windows 宿主脚本强制 `PYTHONUTF8=1`；uvicorn 监听 `ServerConfig.port`（默认 8000） | 1 | 由 `main.py` 保证环境变量先于配置解析注入 | `main.py:start_server()` | [[repos/Langgraph/api-surface]] |
| 根目录探测（≈LOAD_CONFIG） | `detect_project_root()` 以 `pyproject.toml`/`requirements.txt`/`.git`/`main.py` 标记识别项目根，相对路径配置据此解析 | 2 | 依赖仓库标记文件存在；从 `config/` 子目录启动会错位 | `config/system_config.py:detect_project_root()` | [[repos/Langgraph/api-depend]] |
| 配置解析（≈LOAD_DATA） | `config/system_config.py` 系统配置加载器（Server/LLMProfile/Integration 等）+ `config/business_config.py` 业务配置加载器 + 6 个 JSON 目录/策略（`agent_settings`/`budget_policy`/`task_type_catalog`/`complexity_policy`/`intent_catalog`/`route_catalog`）+ `integrationagent.json` | 3 | 字段级校验由 pydantic 承担（越界即拒绝启动，见 §4） | `config/system_config.py`、`config/business_config.py` | [[repos/Langgraph/data-models]] |
| 应用装配（≈INITIAL） | `AgentApplication.from_config_files()` 由配置构造函数入口；`app/container.py` 装配双图与中间件，`bind_kwargs()` 按目标签名裁剪候选 kwargs | 4 | 装配根唯一持有具体实现；领域组件只依赖 `protocols` 导出面 | `app/application.py`、`app/container.py` | [[repos/Langgraph/architecture]] |
| 预算种子装载（≈FETCH_DATA） | `config/budget_policy.json`（level_2 冷启动种子）+ `infra/budget/sources/wiki_card.py` 按 `DEFAULT_STAGES` 与 `allowed_keys` 白名单读取 20_wiki 预算卡 | 5 | 卡片是否升格由 `policy_compiler` 离线门禁判定，运行期不重复判定 | `config/budget_policy.json`、`infra/budget/sources/wiki_card.py` | [[repos/Langgraph/glossary]] |
| 启动期回收与折叠（≈STARTUP） | `GcConfig.on_startup=True` 执行历史会话回收归档；`L3MemoryConfig.fold_on_startup=True` 执行用户级事实折叠 | 6 | 依赖 `data/` 目录可写；关闭见 §3 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 图编译（≈KICKOFF） | `build_master_agent_graph()` 编译主图（`MasterAgentState` + `add_messages` reducer） | 7 | 中间件注入 `memory_recall_top_k` 等运行期参数 | `graphs/master_graph.py:build_master_agent_graph()` | [[repos/Langgraph/data-models]] |
| 请求期运行（≈BROADCAST_STATE） | 每轮按双相位解析预算、注入基线快照、召回记忆与 L3 事实 | 8 | 相位 1 由 planner 侧发起、相位 2 由 worker 侧发起 | `infra/budget/builder.py`、`infra/budget/resolution.py` | [[repos/Langgraph/usecases/单轮问答请求处理]] |

### 配置恢复

| 恢复层次 | 恢复内容 | 顺序依赖 | 跨模块职责 | 来源 | 关联 |
|---|---|---|---|---|---|
| 进程级 | 重启后重新解析 `config/*.json` 与 `config/*.py`；legacy 预算键经 4 个只读 `@property` 兼容壳对外可读 | 需先完成 `detect_project_root()` | 由 pydantic 承担反序列化校验 | `config/system_config.py`、`infra/budget/resolution.py` | [[repos/Langgraph/constraints#7. 版本限定约束]] |
| 应用级 | `AgentApplication.from_config_files()` 重建容器与双图 | 依赖进程级配置就绪 | `app/container.py` 负责实现装配，领域层不感知 | `app/application.py` | [[repos/Langgraph/architecture]] |
| 会话级 | `data/checkpoints/agent_threads.sqlite` 按 `session_id`（= `thread_id`）恢复检查点，已完成 `step_id` 自动跳过（实测恢复 12 个已完成步骤后直接从下一 Step 派发） | 依赖 `CheckpointConfig.backend=sqlite`（切 `memory` 即失效） | 检查点 opener 参数由 `opener_params()` 提供 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 步骤级 | 滚动接力恢复：棒间经 `reinject_baseline` 注入基线快照；熔断判据为 `relay_count > max_step_relays` | 依赖会话级检查点；依赖粗键/细键数值同步 | 接力器只做熔断与通知，不做预算重算 | `components/planning/relay_handler.py` | [[repos/Langgraph/constraints#3. 业务规则约束]] |
| 用户级（`tenant_id` + `user_id`） | L3 用户事实：按复合身份键归并、同 `fact_key` 以最新为准，经 profile_view 折叠后注入 `user_profile['l3_facts']` | 依赖 `L3MemoryConfig.enabled` 且请求带 `user_id` | 缺 `user_id` 时自动降级关闭 L3 写入并告警 | `config/persistence_budget.py` | [[repos/Langgraph/constraints#1. 业务场景约束]] |

## 3. 特性开关

> 模板的 `编译宏 / 函数指针裁减 / 运行时DB开关` 三类在本仓的等价物为：**启动期开关**（仅装配期读取，改后需重启）、**运行时配置开关**（JSON 配置 + 运行期读取）、**CLI 参数开关**（离线编译期一次性生效）。**未发现编译期宏裁减机制**（纯 Python 服务，无 `#ifdef` 类特性宏），亦**未发现关闭硬递归折算的开关** —— 折算恒生效。

| 类别 | 开关 | 默认 | 开启行为 | 关闭行为 | 影响范围 | 依赖特性 | 来源 | 关联 |
|---|---|---|---|---|---|---|---|---|
| 启动期开关 | `CheckpointConfig.backend` | `sqlite` | 线程级检查点落盘 → 断点恢复可用、已完成 `step_id` 可跳过 | 改 `memory`：检查点仅驻内存，进程重启即失，恢复链路清空重跑 | 断点恢复、滚动接力、会话级记忆 | 依赖 `sqlite_path` 目录可写 | `config/persistence_budget.py` | [[repos/Langgraph/constraints#2. 功能特性约束]] |
| 启动期开关 | `GcConfig.on_startup` | `True` | 启动期执行历史会话回收并追加归档 | 关闭：历史会话堆积至磁盘，依赖 `cron` 每日回收兜底 | 磁盘占用 | 依赖 `archive_path` 可写 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 启动期开关 | `L3MemoryConfig.fold_on_startup` | `True` | 启动期执行 L3 事实折叠（同 `fact_key` 取最新） | 关闭：过期/重复事实更晚退出折叠，画像被陈旧事实污染 | 用户级记忆画像 | 依赖 `enabled` 且请求带 `user_id` | `config/persistence_budget.py` | [[repos/Langgraph/constraints#2. 功能特性约束]] |
| 启动期开关 | `L3MemoryConfig.enabled` | 未取证（低置信度） | 允许按复合身份键写/读用户级 L3 事实 | 关闭：跨会话长期记忆不写入、不参与 RAG 注入 | 用户级记忆（`user_profile['l3_facts']`） | 依赖 `salt`/`root` 可写 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| 运行时配置开关 | 预算双相位演化 | 双相位生效（无关闭开关） | 相位 1 用粗键（`complex_plan`）收紧 planner 探测；相位 2 用细键（`complex_plan/write\|2-3`）覆盖 worker 轮次，**只收紧不放开** | 单相位一次性定预算：plan 未生成时无法按执行器签名细化 | 全部执行轮次与探测轮次 | 依赖 `config/budget_key_config.py` 粗细键数值同步 | `config/budget_key_config.py`、`infra/budget/builder.py` | [[repos/Langgraph/glossary]] |
| 运行时配置开关 | 预算四级回退链 | 开启（细键→粗键→种子→默认值） | 细键 level_0 未命中回退粗键 level_1，再回退冷启动种子 level_2 | 回退链断裂（种子文件缺失）即解析异常，整条预算链路失败 | 全场景预算解析 | 依赖 `config/budget_policy.json` 存在 | `infra/budget/resolution.py`、`infra/budget/builder.py` | [[repos/Langgraph/constraints#2. 功能特性约束]] |
| 运行时配置开关 | 预算卡成熟度层白名单 | `DEFAULT_STAGES=("gold","release","debug")` + `allowed_keys` | 仅这三层目录、且键在白名单的卡片被读取 | 层级外卡片静默丢弃，回退 level_2 种子 | 预算卡来源面 | 依赖 wiki vault `20_wiki` 目录存在 | `infra/budget/sources/wiki_card.py` | [[repos/Langgraph/glossary]] |
| 运行时配置开关 | 预算卡升格门禁 | `--min-confidence 0.7` / `--min-sample-size 20` | 同时达标才升格为权威源，运行期直接采信卡片数值 | 未达标（当前 debug 卡 `sample_size=4`、`confidence=0.75`）继续回退 level_2 种子 | 预算权威源 | 依赖 `policy_version` | `infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/constraints#7. 版本限定约束]] |
| 运行时配置开关 | 预算 legacy 键兼容壳 | 开启（4 个只读 `@property`） | `max_rounds`/`max_step_relays`/`max_replans`/`max_concurrency` 仍可从 `BudgetResolution` 读取 | 删除即打断未迁移调用点与既有测试 | 预算读取面 | 依赖 `_LEGACY_KEYS` 映射 | `infra/budget/resolution.py`、`infra/budget/builder.py` | [[repos/Langgraph/data-models]] |
| 运行时配置开关 | `_REQUIRE_APPROVAL_FOR_PUSH` | `True` | git push 需人工审批后才执行 | 关闭即无审批推送，越权风险 | git 工具面 | 与 git 非交互环境变量同用 | `infra/tools/git_tools.py` | [[repos/Langgraph/constraints#6. 安全约束]] |
| 运行时配置开关 | git 非交互环境变量强制注入 | 注入 4 项（`GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=never`、`GIT_ASKPASS=""`、`SSH_ASKPASS=""`） | 无 TTY 环境不会挂等凭据输入 | 不注入：交互式凭据提示在无 TTY 环境永久等待 | git 全部子命令 | 依赖宿主已配好凭据 | `infra/tools/git_tools.py` | [[repos/Langgraph/api-depend]] |
| 运行时配置开关 | LLM 凭据环境变量补空 | `OPENAI_API_KEY` / `OPENAI_BASE_URL` **仅补空、不覆盖显式配置值** | 配置无值时用环境变量补齐，可调用 LLM | 两者皆空：LLM 调用不可用 | 全部 LLM 调用 | 依赖 `LLMProfileConfig` | `config/system_config.py` | [[repos/Langgraph/api-depend]] |
| CLI 参数开关 | `--stages` / `--layer` / `--vault-root` | `gold,release,debug` / `DEFAULT_LAYER` / 必填 | 决定回编译输入的 wiki 卡片层与输出种子层 | 放宽 `--stages` 会把草稿卡当权威源 | 预算种子生成 | 依赖 `--catalog`、`--output` 必填参数 | `infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/human-interfaces]] |

## 4. 配置验证规则

| 配置项 | 校验规则 | 拒绝码/行为 | 来源 | 关联 |
|---|---|---|---|---|
| `max_step_relays` | pydantic `Field(ge=0, le=64)` | 越界抛校验异常，配置解析阶段拒绝（**拒绝码为 pydantic 异常，本仓未定义业务错误码**） | `config/execution_budget.py` | [[repos/Langgraph/constraints#4. 规格约束]] |
| `max_replans` / `max_concurrency` | 整型且 `≥0` | 同上，越界拒绝解析 | `config/execution_budget.py`、`components/planning/dispatcher.py` | [[repos/Langgraph/data-models]] |
| `L3MemoryConfig.retention_days` | 取值范围 `1..3650` | 越界拒绝解析 | `config/persistence_budget.py` | [[repos/Langgraph/data-models]] |
| `LLMProfileConfig.max_retries` | 取值范围 `0..5` | 越界拒绝解析 | `config/system_config.py:LLMProfileConfig` | [[repos/Langgraph/api-depend]] |
| `ServerConfig.workers` | 取值范围 `1..64` | 越界拒绝解析 | `config/system_config.py:ServerConfig` | [[repos/Langgraph/api-surface]] |
| `CheckpointConfig.backend` | `Literal["memory","sqlite"]` | 其他取值拒绝解析 | `config/persistence_budget.py` | [[repos/Langgraph/api-depend]] |
| 预算卡 payload（`max_rounds` 等） | 整型且非负；键须在 `allowed_keys` 白名单内 | 不合规卡片被过滤丢弃 → 回退 level_2 种子（不报错、不中断） | `infra/budget/sources/wiki_card.py` | [[repos/Langgraph/glossary]] |
| 预算卡升格 | `sample_size ≥ 20` 且 `confidence ≥ 0.7` | 未达标不予升格，输出种子 JSON 时按 level_2 兜底 | `infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/constraints#7. 版本限定约束]] |
| `ChatTurnRequest` 字段 | `session_id` 1..128、`user_message` 1..10000、`tenant_id` ≤64、`user_id` ≤128 | 越界由 FastAPI 返回 **422** | `schemas/api.py:ChatTurnRequest` | [[repos/Langgraph/api-surface]] |
| `FallbackPlan.retry_budget` | 取值域 `0..3` | 越界被 pydantic 拒绝 | `schemas/decision.py:FallbackPlan` | [[repos/Langgraph/data-models]] |
| 内部对象（`ImmutableSchema`） | `frozen` + `extra=forbid` | 多余字段直接校验失败（与 `BoundaryRequestSchema` 的 `extra=ignore` 形成对照） | `schemas/base.py:ImmutableSchema` | [[repos/Langgraph/data-models]] |
| 接力计数 | `relay_count > max_step_relays` 才熔断 | 超限抛 `RuntimeError`（**运行期熔断，非配置校验**） | `components/planning/relay_handler.py` | [[repos/Langgraph/constraints#3. 业务规则约束]] |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `recursion_per_round` 调小 | 运行期硬上限折算值下降 | 硬递归上限可能低于软熔断阈值 → 直接硬崩溃（实测 12 次 / 6 次） | [[repos/Langgraph/constraints#3. 业务规则约束]] |
| `max_rounds` 调大 | 硬递归折算值同步上升 | 若忘记同步折算即退化为静态 120 硬崩溃 | [[repos/Langgraph/api-depend]] |
| `max_step_relays` 调大 | 单步总轮次上限上升（判据 `>` 故实际最多 `max_step_relays + 1` 棒） | 单步墙钟与 LLM 调用量线性上升（实测 2925s / 190 次写盘） | [[repos/Langgraph/glossary]] |
| `max_concurrency` 调大 | 同轮并行 step 上限提高 | 并发写盘与预算消耗放大，撞 `max_context_bytes=49152` | [[repos/Langgraph/data-models]] |
| `memory_recall_top_k` 调大 | 每轮 RAG 上下文体积增大 | 逼近 48KB 配额，触发上下文 offload | [[repos/Langgraph/data-models]] |
| `CheckpointConfig.backend` 由 `sqlite` 改 `memory` | 检查点后端切换 | 线程级断点恢复失效，接力/恢复链路清空重跑 | [[repos/Langgraph/data-models]] |
| `retention_days` 调大 | 用户级记忆归档窗口延长 | 磁盘增长、陈旧事实更晚退出折叠 | [[repos/Langgraph/data-models]] |
| `L3MemoryConfig.salt` 更换 | 目录命名空间全量切换 | 既有用户级记忆不可见（等价于清空长期画像） | [[repos/Langgraph/constraints#6. 安全约束]] |
| `GcConfig.on_startup` 由 `True` 改 `False` | 启动期不再回收 | 历史会话堆积至 `cron=03:00` 每日回收兜底 | [[repos/Langgraph/data-models]] |
| `DEFAULT_STAGES` 放宽（追加草稿层） | 预算卡来源面扩大 | 未经门禁的卡片参与解析，预算数值可能被低样本经验覆盖 | [[repos/Langgraph/glossary]] |
| `--min-sample-size` / `--min-confidence` 调低 | 升格门槛降低 | 低样本卡片被写进种子 JSON，全局默认预算被固化 | [[repos/Langgraph/glossary]] |
| `policy_version` 变更 | 种子 JSON 版本号变化 | 新旧种子口径混用，解析结果不可复现 | [[repos/Langgraph/glossary]] |

## 规格影响的页面

- 可配置项 → [[repos/Langgraph/api-surface]]、[[repos/Langgraph/human-interfaces]]
- 配置加载（初始化阶段） → [[repos/Langgraph/architecture]]、[[repos/Langgraph/data-models]]
- 配置加载（配置恢复） → [[repos/Langgraph/data-models]]
- 特性开关 → [[repos/Langgraph/constraints]]、[[repos/Langgraph/glossary]]
- 配置验证规则 → [[repos/Langgraph/api-surface]]、[[repos/Langgraph/constraints]]
- 参数使用场景 → [[repos/Langgraph/usecases/单轮问答请求处理]]、[[repos/Langgraph/usecases/流式问答请求处理]]、[[repos/Langgraph/usecases/长程任务执行与滚动接力]]

---

## 附录A: 决策追溯

| 决策点 | 选择方案 | 否决方案 | 否决原因 | 选择理由 | 来源 |
|---|---|---|---|---|---|
| 硬递归上限口径 | 运行期按 `max_rounds × recursion_per_round` 折算 | 静态 `recursion_limit=120` 兜底 | 静态值先于软熔断触发，表现为硬崩溃而非接力接管（实测 12 次 / 6 次） | 保证软熔断先触发、接力机制得以接管 | `infra/deepagent/runner.py`、`docs/reports/长程任务分析报告1.md` |
| 配置入口 | 单一 `AGENT_CONFIG_PATH` + `detect_project_root()` 标记探测 | 多处默认路径 / 绝对路径硬编码 | 换工作目录即配置解析错位 | 一份配置、一处定位，便于容器化与本地同构 | `config/system_config.py:detect_project_root()`、`main.py:start_server()` |
| 预算演化时机 | 双相位（相位 1 粗键收 planner、相位 2 细键收 worker） | 单相位一次性定预算 | plan 未生成时无法按执行器签名细化 | 分相位才能既约束规划探测、又约束执行轮次 | `config/budget_key_config.py`、`docs/spec/SPEC-全链路资源预算收口提案.md` |
| 预算权威源 | 门禁（20 样本 / 0.7 置信度）通过后才升格 | 直接采信 wiki 预算卡 | 低样本卡片把偶发经验固化为全局默认 | 冷启动可运行 + 渐进取证 | `infra/budget/policy_compiler.py:main()` |
| legacy 预算键 | 保留 4 个只读 `@property` 兼容壳 | 直接删除 `_LEGACY_KEYS` | 打断未迁移调用点与既有测试 | 平滑迁移、零停机 | `infra/budget/resolution.py`、`infra/budget/builder.py` |
| 装配期参数传递 | `bind_kwargs()` 按目标签名裁剪候选 kwargs | 手写固定参数表 | 每加一个配置字段都要改装配代码，易漏传 | 新增配置字段时装配代码零改动 | `infra/param_binding.py:bind_kwargs()`、`app/container.py` |
| 契约字段严格度 | 三分冻结基类（内部 `forbid` / 边界与 LLM 输出 `ignore`） | 全仓统一 `forbid` 或统一 `ignore` | 统一 `forbid` 会因上游新增字段即 422；统一 `ignore` 会让内部字段拼错被静默接受 | 内部严格、外部宽容的分层口径 | `schemas/base.py:ImmutableSchema` |
