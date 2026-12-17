---
title: Langgraph 设计约束与规格
type: constraints
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/config/execution_budget.py
  - repos/Langgraph/config/budget_policy.json
  - repos/Langgraph/config/system_config.py:LLMProfileConfig
  - repos/Langgraph/config/system_config.py:ServerConfig
  - repos/Langgraph/config/system_config.py:IntegrationConfig
  - repos/Langgraph/config/persistence_budget.py:CheckpointConfig
  - repos/Langgraph/config/persistence_budget.py:GcConfig
  - repos/Langgraph/config/persistence_budget.py:L3MemoryConfig
  - repos/Langgraph/infra/budget/policy_compiler.py:main()
  - repos/Langgraph/infra/budget/sources/wiki_card.py
  - repos/Langgraph/infra/budget/resolution.py
  - repos/Langgraph/infra/deepagent/runner.py
  - repos/Langgraph/infra/tools/git_tools.py
  - repos/Langgraph/components/planning/relay_handler.py
  - repos/Langgraph/components/planning/dispatcher.py
  - repos/Langgraph/schemas/decision.py:FallbackPlan
  - repos/Langgraph/schemas/api.py:ChatTurnRequest
  - repos/Langgraph/protocols/__init__.py
  - repos/Langgraph/docs/spec/SPEC-全链路资源预算收口提案.md
confidence: medium
status: active
---

# Langgraph 设计约束与规格

> 底线一句话：**预算即行为天花板** —— 硬递归上限必须由 `max_rounds × recursion_per_round` 动态折算，保证软熔断（单棒轮次 × 接力上限）先于 LangGraph 硬递归触发；预算细化只收紧不放开，验收即收卷。
> 覆盖范围：预算与接力治理、契约冻结风格、持久化与三层记忆、外部依赖与安全、资源开销量级。
> 本页为约束与规格统一入口，接口签名归 [[repos/Langgraph/api-surface]]，外部依赖归 [[repos/Langgraph/api-depend]]，结构定义归 [[repos/Langgraph/data-models]]。

## 设计原则与约束缘由

1. **软熔断先于硬递归**：静态 `recursion_limit=120` 若不作轮次折算，会先于软熔断触发 → LangGraph 硬崩溃（4 轮端到端观测中 run1 崩 12 次、run2 崩 6 次）。故引入 `recursion_per_round=4` 动态折算（16 轮 → 64，24 轮 → 96，48 轮 → 192）。
2. **依赖倒置单一出口**：`protocols/__init__.py` 注释明确「严禁直接依赖具体实现类」，领域组件只依赖协议；装配根（`app/container.py`）是唯一的实现装配点。
3. **契约三分冻结**：`frozen` + `extra=forbid/ignore` 三种基类风格，把「内部严格 / 外部宽容」固化为契约。
4. **预算细化单向**：相位 2 细化键只能收紧相位 1 粗键，避免运行期预算跳变。
5. **验收即收卷**：每步以机械 `exists` 判据收敛，通过即终止，不跑满预算（轮次预算是行为天花板，不是需求）。
6. **断点恢复不清库**：`session_id` 即 `thread_id`，恢复后跳过已完成 `step_id`。
7. **装配期参数自适应**：`infra/param_binding.py:bind_kwargs()` 按目标签名裁剪候选 kwargs，使新增配置字段时装配代码零改动。

*(上述缘由中「为什么这样选」的部分来自 SPEC 与复盘报告，属工程经验归纳，非源码注释直述，故本页整体 confidence: medium)*

## 约束分类索引

| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 7 |
| 功能特性约束 | [[#2. 功能特性约束]] | 9 |
| 业务规则约束 | [[#3. 业务规则约束]] | 12 |
| 规格约束 | [[#4. 规格约束]] | 13 |
| 硬件约束 | [[#5. 硬件约束]] | 1 |
| 安全约束 | [[#6. 安全约束]] | 4 |
| 版本限定约束 | [[#7. 版本限定约束]] | 2 |

## 1. 业务场景约束

| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 可配置参数 | 单步滚动接力上限 `max_step_relays` | 取值域 `ge=0, le=64`，预算种子默认 3（`components/planning/dispatcher.py` 另有默认 8），改动即改变单步总轮次上限 | `config/execution_budget.py`、`config/execution_budget.py`（`max_step_relays` 字段） | [[repos/Langgraph/data-models]] |
| 可配置参数 | 硬递归折算系数 `recursion_per_round` | 默认 4；运行期硬上限 = `max_rounds × recursion_per_round`，改动会直接改变 LangGraph 硬熔断点 | `config/execution_budget.py`、`infra/deepagent/runner.py` | [[repos/Langgraph/api-depend]] |
| 可配置参数 | 任务类型 × 复杂度预算种子 | `chitchat/low` 8-2-0-2、`general_qa/medium` 10-2-2-4、`complex_plan/high` 16-3-3-6（依次为 `max_rounds`/`max_step_relays`/`max_replans`/`max_concurrency`），无预算卡命中时按此兜底 | `config/budget_policy.json` | [[repos/Langgraph/glossary]] |
| 可配置参数 | 上下文与召回配额 | `max_context_bytes=49152`、`max_probe_obs_chars=3000`、`memory_recall_top_k=5` | `config/budget_policy.json` | [[repos/Langgraph/data-models]] |
| 场景支持 | 仅支持 3 类 task_type 与 3 档 complexity | 预算定键链路 `intent → task_type → complexity → level_N 键`，目录仅枚举 `chitchat`/`general_qa`/`complex_plan` 与 `low`/`medium`/`high` | `config/task_type_catalog.json`、`config/complexity_policy.json` | [[repos/Langgraph/glossary]] |
| 场景不支持 | 未传 `user_id` 时禁用用户级 L3 记忆 | 请求缺 `user_id` 时自动降级关闭 L3 写入并告警，复合身份键 `(tenant_id, user_id)` 不完整即不落盘 | `config/persistence_budget.py:L3MemoryConfig`、`schemas/api.py:ChatTurnRequest` | [[repos/Langgraph/api-surface]] |
| 接口规格 | 对外接口面仅 HTTP + SSE | 5 条路由（`/health`、`/v1/agent/chat`、`/v1/agent/chat/stream`、`/v1/ops/observability/inspect`、`/v1/ops/observability/report`）；未见 RPC/MQ 出口 | `api/server.py:router`、`api/ops_router.py:ops_router` | [[repos/Langgraph/api-surface]] |

## 2. 功能特性约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 依赖倒置统一出口 | 领域组件只能依赖 `protocols/__init__.py` 导出的 20 个协议，不得直接依赖具体实现类 | 旁路 import 使替换实现/单测打桩失效，装配根失去唯一性 | `protocols/__init__.py` | [[repos/Langgraph/architecture]] |
| 设计原则 | 契约三分冻结风格 | `ImmutableSchema`（frozen+forbid，内部对象）/ `LLMOutputSchema`（frozen+ignore，容忍 LLM 多余字段）/ `BoundaryRequestSchema`（frozen+ignore，兼容上游） | 用错基类会导致上游新增字段即 422，或内部字段拼错被静默接受 | `schemas/base.py:ImmutableSchema` | [[repos/Langgraph/data-models]] |
| 设计原则 | 装配期签名自适应绑定 | `bind_kwargs(target, candidates)`：目标声明 `**kwargs` → 全量透传；否则仅保留签名真实存在的关键字参数；`inspect.signature` 抛 `TypeError/ValueError` → 退化为全量透传 | 手写死参数表则每加一个配置字段都要改装配代码，易漏传 | `infra/param_binding.py:bind_kwargs()` | [[repos/Langgraph/architecture]] |
| 初始化恢复 | 单一代配置入口 + 根目录探测 | 配置路径由 `AGENT_CONFIG_PATH`（默认 `config/agent_settings.json`）决定；`detect_project_root()` 以 `pyproject.toml`/`requirements.txt`/`.git`/`main.py` 标记识别项目根 | 换工作目录（如从 `config/` 启动）会使相对路径配置解析错位 | `config/system_config.py:detect_project_root()` | [[repos/Langgraph/api-depend]] |
| 初始化恢复 | 启动期自动回收/折叠 | `GcConfig.on_startup=True`、`L3MemoryConfig.fold_on_startup=True` 在启动阶段执行磁盘回收与 L3 事实折叠 | 关闭后历史会话与过期事实长期堆积，画像被陈旧事实污染 | `config/persistence_budget.py:GcConfig`、`config/persistence_budget.py:L3MemoryConfig` | [[repos/Langgraph/data-models]] |
| 兼容性 | 预算 legacy 键保留 | `BudgetResolution` 上保留 `max_rounds`/`max_step_relays`/`max_replans`/`max_concurrency` 四个只读 `@property` 作向后兼容壳 | 直接删除 `_LEGACY_KEYS` 会打断未迁移调用点与既有测试 | `infra/budget/resolution.py`、`infra/budget/builder.py` | [[repos/Langgraph/api-surface]] |
| 特性开关 | 预算卡成熟度层白名单 | `DEFAULT_STAGES=("gold","release","debug")` + `allowed_keys` 白名单过滤，层级外的预算卡直接丢弃 | 放松白名单会把草稿卡当权威源，预算被未经门禁的数值覆盖 | `infra/budget/sources/wiki_card.py` | [[repos/Langgraph/glossary]] |
| 特性开关 | 持久化后端三选一开关 | `CheckpointBackendKind = Literal["memory","sqlite"]`（默认 `sqlite`）+ `L3MemoryConfig.enabled` | 后端切换为 `memory` 后线程级断点恢复失效，接力/恢复链路静默降级 | `config/persistence_budget.py:CheckpointConfig` | [[repos/Langgraph/api-depend]] |
| 回退策略 | 预算解析四级回退链 | 细键（level_0）→ 粗键（level_1）→ 冷启动种子（level_2，`config/budget_policy.json`）→ 默认值；门禁未过的 debug 卡（当前 `sample_size=4`、`confidence=0.75`）不升格，继续回退种子 | 回退链断裂（如种子文件缺失）会抛解析异常，整条预算链路失败 | `infra/budget/resolution.py`、`infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/glossary]] |

## 3. 业务规则约束

| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 硬递归上限必须按轮次折算 | `recursion_limit = max_rounds × recursion_per_round`（16→64 / 24→96 / 48→192），静态 120 仅作兜底 | 不折算时静态 120 先于软熔断触发 → LangGraph 硬崩溃（实测 12 次 / 6 次） | `infra/deepagent/runner.py`、`docs/reports/长程任务分析报告1.md` | [[repos/Langgraph/api-depend]] |
| 业务逻辑 | 接力熔断判据必须用 `>` 而非 `>=` | 只有 `relay_count > max_step_relays` 才抛 `RuntimeError`，即单步实际最多跑 `max_step_relays + 1` 棒 | 改成 `>=` 会使实际执行棒数少 1（实测单步跑 4 棒只记 3 条日志） | `components/planning/relay_handler.py` | [[repos/Langgraph/data-models]] |
| 业务逻辑 | 预算细化「只收紧不放开」 | 相位 2 细键取值必须 ≤ 相位 1 粗键取值 | 放开会导致运行期预算跳变，相位 1 给 planner 设的约束失效 | `docs/spec/SPEC-全链路资源预算收口提案.md` | [[repos/Langgraph/glossary]] |
| 业务逻辑 | 粗键与细键数值必须同步 | `complex_plan` 与 `complex_plan/write\|2-3` 必须同为 16/3/3/6 | 不同步则相位 1 ↔ 相位 2 出现预算跳变 | `config/budget_key_config.py`、`config/budget_policy.json` | [[repos/Langgraph/glossary]] |
| 业务逻辑 | 预算卡升格门禁 | 需 `min_sample_size=20` 且 `min_confidence=0.7` 才升格为权威源 | 样本不足即升格会把偶然经验固化为全局默认 | `infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/glossary]] |
| 业务逻辑 | 记忆按复合身份键归并 | L3 按 `(tenant_id, user_id)` 归并，同 `fact_key` 以最新事实为准 | 复键写偏会污染用户长期画像或跨会话串味 | `config/persistence_budget.py:L3MemoryConfig` | [[repos/Langgraph/data-models]] |
| 并发 | 并发度是上限而非期望 | `max_concurrency`（complex_plan=6、general_qa=4、chitchat=2）受 DAG 依赖链约束，实测 22 步计划仅 1 次双步并行 | 按上限满并发会同时触发多笔写盘与预算消耗，突破 `max_context_bytes` 配额 | `config/budget_policy.json`、`components/planning/dispatcher.py` | [[repos/Langgraph/data-models]] |
| 可靠性 | 验收即收卷 | 步骤声明的 `exists` 判据通过即终止该步，不跑满预算 | 跑满 48×6 预算会出现「索引已写仍继续深挖」的过度理解（run4 汇总类步骤用 4 棒才收敛） | 知识卡 info_reflect_kbgen_playbook_v1（external: 知识库生成复盘手册 (2026-12-17)） | [[repos/Langgraph/glossary]] |
| 可靠性 | 断点恢复不得清库重跑 | 复用同一 `session_id`（= `thread_id`）重启，检查点自动跳过已完成 `step_id` | 清库会丢弃已完成步骤记录，重跑已完成的 12 个检查点步骤 | `config/persistence_budget.py:CheckpointConfig` | [[repos/Langgraph/data-models]] |
| 资源内存 | 工具输出必须截断 | log 默认 20（上限 100）、show 默认 4000（上限 20000）、diff 上限 12000 字符 | 不截断则大 diff/长日志撑爆上下文，触发 offload 或不可逆预算消耗 | `infra/tools/git_tools.py` | [[repos/Langgraph/api-depend]] |
| 取舍缺陷 | 包 `__all__` 存在悬空符号 | `schemas/__init__.py` 的 `__all__` 列出 `FallbackTrigger`、`FailureCategory`，`protocols/__init__.py` 列出 `ToolCapableAgentProtocol`，但文件头均未 import | `from schemas import FallbackTrigger` 与 `from protocols import ToolCapableAgentProtocol` 直接失败，`import *` 亦报错（文本事实 high，设计意图 low） | `schemas/__init__.py`、`protocols/__init__.py` | [[repos/Langgraph/api-surface]] |
| 取舍缺陷 | 装配点疑似签名不匹配 | `app/container.py` 的 `_build_graph_middlewares` 只定义 4 个参数，但两处调用均传入 `memory_recall_top_k=` 关键字 | 按当前源码会抛 `TypeError`（推断，未运行验证，低置信度） | `app/container.py` | [[repos/Langgraph/architecture]] |

## 4. 规格约束

| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | 硬递归上限（动态折算） | `max_rounds × recursion_per_round` = 64 / 96 / 192 | 运行时可配 | 触及即 LangGraph 硬中断 | `infra/deepagent/runner.py` | 静态兜底 120 已降级为兜底，非权威口径 | [[repos/Langgraph/api-depend]] |
| 容量 | 单步轮次上限 | `max_rounds`（16）× `max_step_relays`（3）= 48 轮 | 运行时可配 | 软熔断 → 发接力信号 | `config/budget_policy.json` | — | [[repos/Langgraph/glossary]] |
| 档位 | `max_rounds` 分档 | chitchat 8 / general_qa 10 / complex_plan 16 | 运行时可配 | 超限触发接力 | `config/budget_policy.json` | — | [[repos/Langgraph/glossary]] |
| 档位 | `max_step_relays` 分档 | chitchat 2 / general_qa 2 / complex_plan 3 | 运行时可配（`ge=0, le=64`） | 超限抛 `RuntimeError` | `config/execution_budget.py` | 调度器另有默认 8，与种子 3 不一致 | [[repos/Langgraph/glossary]] |
| 档位 | `max_replans` 分档 | chitchat 0 / general_qa 2 / complex_plan 3 | 运行时可配（≥0） | 超限后不再重规划，按当前状态收尾 | `config/budget_policy.json` | — | [[repos/Langgraph/glossary]] |
| 档位 | `max_concurrency` 分档 | 2 / 4 / 6 | 运行时可配 | 受 DAG 依赖链约束自动降并发 | `config/budget_policy.json` | — | [[repos/Langgraph/data-models]] |
| 内存 | 上下文字节配额 | `max_context_bytes=49152` | 运行时可配 | 超限触发上下文 offload/nudge | `config/budget_policy.json` | — | [[repos/Langgraph/data-models]] |
| 容量 | LLM 调用超时与重试 | `timeout_seconds=15.0`、`max_retries=2`（0..5） | 运行时可配 | 重试耗尽交由异常恢复层 | `config/system_config.py:LLMProfileConfig` | — | [[repos/Langgraph/api-depend]] |
| 容量 | 服务请求超时与端口 | `request_timeout_seconds=60.0`、`port=8000`、`workers 1..64` | 运行时可配 | 超时返回错误响应 | `config/system_config.py:ServerConfig` | — | [[repos/Langgraph/api-surface]] |
| 容量 | 恢复重试预算 | `FallbackPlan.retry_budget` 0..3 | 运行时可配 | 越界被 pydantic 校验拒绝 | `schemas/decision.py:FallbackPlan` | — | [[repos/Langgraph/data-models]] |
| 容量 | 请求字段长度上限 | `session_id` 1..128、`user_message` 1..10000、`tenant_id` ≤64、`user_id` ≤128 | 编译期固定 | 越界 422 拒绝 | `schemas/api.py:ChatTurnRequest` | — | [[repos/Langgraph/api-surface]] |
| 容量 | 用户级记忆保留期 | `retention_days=180`（1..3650） | 运行时可配 | 超期按月归档、不参与折叠 | `config/persistence_budget.py:L3MemoryConfig` | — | [[repos/Langgraph/data-models]] |
| 性能 | 会话/外部进程超时 | 会话总时长硬上限 12000s；git 本地 30s、远程 120s | 编译期固定 | 触及时强制终止（实测前序浪费 128.9 分钟后被截断） | `docs/reports/长程任务分析报告1.md`、`infra/tools/git_tools.py` | — | [[repos/Langgraph/api-depend]] |

## 5. 硬件约束

> 本仓为纯 Python 服务（FastAPI + LangGraph），**无板型能力 / 寄存器 / FPGA / 硬件特性开关类约束 —— 未发现出处**（confidence: low）。
> 唯一与宿主环境相关的约束如下表。

| 类别 | 约束 | 描述 | 来源 | 影响 | 关联 |
|---|---|---|---|---|---|
| 运行时环境 | 宿主需提供 node 可执行文件 | `IntegrationConfig.node_executable="node"`，MCP/工具链场景依赖外部 Node 进程 | `config/system_config.py:IntegrationConfig` | 缺 node 时 MCP 外部工具不可挂载 | [[repos/Langgraph/api-depend]] |

## 6. 安全约束

| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| L3 记忆目录名不得含明文 PII | `L3MemoryConfig.salt="isomorphic-l3"` 参与目录名派生，换盐即换命名空间 | `config/persistence_budget.py:L3MemoryConfig` | 明文身份信息落进文件系统路径，敏感信息泄露且无法按盐轮换 | [[repos/Langgraph/data-models]] |
| git push 必须人工审批且非交互 | `_REQUIRE_APPROVAL_FOR_PUSH=True`，并强制注入 `GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=never`、`GIT_ASKPASS=""`、`SSH_ASKPASS=""` | `infra/tools/git_tools.py` | 无审批即越权推送；交互式凭据提示在无 TTY 环境挂死 | [[repos/Langgraph/api-depend]] |
| 密钥文件不可读 | `config/.env` 与仓库根 `.env` 受安全规则保护，仅登记存在性、不读取内容 | `config/.env` | 凭据被写入知识库或日志，形成二次泄露 | [[repos/Langgraph/api-depend]] |
| 对外 HTTP 接口未见鉴权出处 | 5 条路由均未取证到鉴权/限流依赖（`api/middlewares.py` 未逐一取证） | `api/server.py:router`、`api/middlewares.py` | 若部署在非受信网络即等同于开放 Agent 调用入口（未发现出处，confidence: low） | [[repos/Langgraph/api-surface]] |

## 7. 版本限定约束

| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| 预算卡权威源仍为冷启动种子 | debug 层预算卡 `sample_size=4`、`confidence=0.75`，未过 20 样本 / 0.7 置信度门禁，解析器回退 level_2 种子（`config/budget_policy.json`，`policy_version=v1`） | 样本累积到 20 且置信度 ≥0.7 后自动升格为权威源 | `infra/budget/policy_compiler.py:main()` | [[repos/Langgraph/glossary]] |
| legacy 预算键仅作兼容壳 | 4 个只读 `@property` 保留，非权威读取路径 | 迁移完成后移除 | `infra/budget/resolution.py` | [[repos/Langgraph/data-models]] |

## 变更检查单

| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 修改 `max_rounds` 或 `recursion_per_round` | 硬递归上限折算是否同步、软熔断是否仍先触发（64 < 120 且 < 折算值） | 业务逻辑 / 规格 | [[repos/Langgraph/api-depend]] |
| 修改任意预算卡数值 | 粗键与细键同步、只收紧不放开、`policy_compiler` 回编译种子 | 业务逻辑 / 特性开关 | [[repos/Langgraph/glossary]] |
| 新增一个预算项 | `BudgetCard`/`BudgetPayload`/`BudgetResolution`/`builder`/`policy_compiler` 五处同步（OCP 散弹点） | 功能特性 | [[repos/Langgraph/data-models]] |
| 修改 `MasterAgentState` 字段 | `TypedDict(total=False)` 增量语义、`extract_domain_context_from_state()` 的消息映射、`add_messages` Reducer 不得被覆盖 | 业务逻辑 / 兼容性 | [[repos/Langgraph/data-models]] |
| 新增 checkpoint 后端 | `CheckpointBackendKind` 字面量、`opener_params()` 返回值、注册表按签名自发现 | 特性开关 / 兼容性 | [[repos/Langgraph/api-depend]] |
| 修改任何 `__all__` | 检查文件头是否已 import（现存 3 处悬空符号） | 取舍缺陷 | [[repos/Langgraph/api-surface]] |
| 修改 `app/container.py` 装配调用 | `bind_kwargs()` 裁剪结果与中间件函数签名是否匹配（现存在 `memory_recall_top_k` 传参疑点） | 取舍缺陷 | [[repos/Langgraph/architecture]] |
| 修改 `L3MemoryConfig` | 复合身份键 `(tenant_id, user_id)`、`salt` 轮换、`retention_days` 归档语义 | 安全 / 规格 | [[repos/Langgraph/data-models]] |
| 修改会话时长上限或工具截断阈值 | 上下文预算（49152 字节）与 `offload_nudge` 时机是否仍成立 | 资源内存 / 性能 | [[repos/Langgraph/api-depend]] |
| 修改对外 HTTP 路由或 SSE 事件枚举 | `ChatTurnRequest`/`ChatTurnResponse` 字段约束与 `StreamEvent.to_sse_frame()` 帧格式 | 接口规格 | [[repos/Langgraph/api-surface]] |
| 触碰 `.env` 或密钥类文件 | 安全规则（拒读）、环境变量覆盖顺序（`OPENAI_API_KEY`/`OPENAI_BASE_URL` 仅补空不覆盖显式值） | 安全 | [[repos/Langgraph/api-depend]] |

## 取值变更影响

| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `recursion_per_round` 调小 | 运行期硬上限折算值下降 | 硬递归上限可能低于软熔断阈值 → 直接硬崩溃（实测 12/6 次） | [[repos/Langgraph/api-depend]] |
| `max_step_relays` 调大 | 单步总轮次上限 = `max_rounds × (relays + 1)` 棒 | 单步墙钟与 LLM 调用量线性上升（实测 2925s / 190 写盘） | [[repos/Langgraph/glossary]] |
| `max_rounds` 调大 | 硬递归折算值同步上升 | 若忘记同步折算即退化为静态 120 硬崩溃 | [[repos/Langgraph/api-depend]] |
| `CheckpointConfig.backend` 由 `sqlite` 改 `memory` | 检查点后端切换 | 线程级断点恢复失效，接力/恢复链路清空重跑 | [[repos/Langgraph/data-models]] |
| `memory_recall_top_k` 调大 | 每轮 RAG 上下文体积增大 | 逼近 `max_context_bytes=49152`，触发上下文 offload | [[repos/Langgraph/data-models]] |
| `retention_days` 调大 | 用户级记忆归档窗口延长 | 磁盘增长、陈旧事实更晚退出折叠 | [[repos/Langgraph/data-models]] |
| `max_concurrency` 调大 | 同轮并行 step 上限提高 | 并发写盘与预算消耗放大，撞 `max_context_bytes` | [[repos/Langgraph/data-models]] |
| `L3MemoryConfig.salt` 更换 | 目录命名空间全量切换 | 既有用户级记忆不可见（等价于清空长期画像） | [[repos/Langgraph/data-models]] |

## 约束影响的页面

- 预算/接力/递归类约束 → [[repos/Langgraph/data-models]]、[[repos/Langgraph/api-depend]]、[[repos/Langgraph/glossary]]
- 接口规格与导出面约束 → [[repos/Langgraph/api-surface]]
- 分层与装配原则类约束 → [[repos/Langgraph/architecture]]、[[repos/Langgraph/overview]]
- 持久化与安全类约束 → [[repos/Langgraph/data-models]]、[[repos/Langgraph/api-depend]]

---

## 附录A: 决策追溯

| 决策点 | 选择方案 | 否决方案 | 否决原因 | 选择理由 | 来源 |
|---|---|---|---|---|---|
| 硬递归上限口径 | 运行期按 `max_rounds × recursion_per_round` 折算 | 静态 `recursion_limit=120` 兜底 | 静态值会先于软熔断触发，硬崩溃而非接力接管（实测 12/6 次） | 保证软熔断先触发、接力机制得以接管 | `infra/deepagent/runner.py`、`docs/reports/长程任务分析报告1.md` |
| 预算卡权威性来源 | 经门禁（20 样本 / 0.7 置信度）后才升格，未过则回退 level_2 种子 | 直接以 wiki 卡片为权威源 | 低样本卡片会把偶发经验固化为全局默认 | 冷启动可运行 + 渐进取证 | `infra/budget/policy_compiler.py:main()` |
| 预算演化时机 | 双相位（相位 1 粗键收 planner、相位 2 细键收 worker） | 单相位一次性定预算 | plan 未生成时无法按执行器签名细化 | 分相位才能既约束规划探测、又约束执行轮次 | `docs/spec/SPEC-全链路资源预算收口提案.md` |
