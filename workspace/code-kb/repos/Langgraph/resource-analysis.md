---
title: Langgraph 资源占用分析
type: resource-analysis
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/config/budget_policy.json
  - repos/Langgraph/config/persistence_budget.py
  - repos/Langgraph/config/system_config.py
  - repos/Langgraph/config/execution_budget.py
  - repos/Langgraph/config/agent_settings.json
  - repos/Langgraph/schemas/api.py:ChatTurnRequest
  - repos/Langgraph/infra/deepagent/runner.py
  - repos/Langgraph/infra/tools/git_tools.py
  - repos/Langgraph/infra/observability/core.py
  - repos/Langgraph/infra/budget/policy_compiler.py:main()
  - repos/Langgraph/components/planning/relay_handler.py
  - docs/reports/长程任务分析报告1.md
  - docs/spec/Large_Log_Analysis_Spec.md
confidence: medium
status: active
---

## Resource Analysis 代码仓模块资源占用分析

## 文档目标

统一梳理 Langgraph（LangGraph Agent 服务）全模块的**外部输入资源**、**核心关注资源**、资源开销与瓶颈，为各业务场景提供性能、IO、存储约束依据。

> **量级口径说明**：下表数值优先取源码/配置中可核验的硬数值（超时、配额、上限、字段长度域）；**QPS、文件大小区间、峰值内存**在代码中不存在，凡属推断一律标注「(低置信度)」并给出推算依据。运行期实测值来自 4 轮端到端任务观测（墙钟 612s / 638s / 1200s / 2925s，写盘 4 / 45 / 79 / 190 文件，`httpx` 1060 次往返）。
> **适配说明**：本仓无 MySQL / Redis / K8s 类中间件；§2.1 的等价物为**嵌入式 SQLite 线程检查点库**，§2.2 的等价物为**进程内会话级/会话间记忆**。

# 1 全量外部输入资源 External Input

## 1.1 网络类外部输入

| 资源标识 | 来源方 | 数据格式 | 调用模块/接口 | 关联场景 | 输入量级特征 |
|---|---|---|---|---|---|
| HTTP `POST /v1/agent/chat` | 上游调用方（前端/服务间，身份未取证） | JSON `ChatTurnRequest` | `api/server.py` → master agent 图 | [[repos/Langgraph/usecases/单轮问答请求处理]] | 单请求 body ≤ 10.3KB（`user_message` ≤10000 字符、`session_id` ≤128、`tenant_id` ≤64、`user_id` ≤128）；QPS 未取证，单实例按 workers=1 推算 1~20 QPS (低置信度) |
| HTTP `POST /v1/agent/chat/stream` | 同上 | SSE 帧（`StreamEvent.to_sse_frame()`） | `api/server.py` → 图（流式） | [[repos/Langgraph/usecases/流式问答请求处理]] | 单连接存活 ≤ `request_timeout_seconds=60.0`s；帧数未取证，按 token 级推算 10~1000 帧/请求 (低置信度) |
| HTTP `GET /health` | 探活（网关 / K8s 探针） | 响应体字段未取证 | `api/server.py` | 全场景 | 0.1~1 QPS（探针 10~60s 一次）(低置信度) |
| HTTP `POST /v1/ops/observability/inspect` | 运维 / 观测脚本 | JSON | `api/ops_router.py` | [[repos/Langgraph/usecases/长程任务执行与滚动接力]] | ≤1 QPS（人工触发）(低置信度)；响应体积未见截断出处 |
| HTTP `POST /v1/ops/observability/report` | 运维 | JSON / HTML 报告 | `api/ops_router.py` | [[repos/Langgraph/usecases/长程任务执行与滚动接力]] | ≤0.1 QPS；单次响应 MB 级 (低置信度) |
| LLM 网关响应（OpenAI 兼容 `/chat/completions`） | LLM 服务（`OPENAI_BASE_URL`） | JSON completion | LLM 客户端（`LLMProfileConfig`） | 全场景 | 单次 1~64KB (低置信度)；单次超时 15.0s、`max_retries=2` → 单轮 ≤3 次往返；实测单任务累计 1060 次 |
| git 远端（clone / pull / push） | git 服务端 | git pack / diff 文本 | `infra/tools/git_tools.py` | [[repos/Langgraph/usecases/长程任务执行与滚动接力]] | 远程超时 120s、本地 30s；单次 diff 输出截断 12000 字符；log 默认 20 行（上限 100） |

## 1.2 存储文件类外部输入

| 文件路径/存储Key | 存储介质 | 读取方式 | 消费模块 | 关联场景 | 文件大小区间 |
|---|---|---|---|---|---|
| `config/agent_settings.json` + `budget_policy.json` + `task_type_catalog.json` + `complexity_policy.json` + `intent_catalog.json` + `route_catalog.json` | 本地磁盘 | 启动期全量读 | 配置加载器（`config/system_config.py`、`config/business_config.py`） | 全场景 | 6 文件合计 < 64KB (低置信度) |
| `config/.env`、仓库根 `.env` | 本地磁盘 | **拒读**（安全规则，仅登记存在性） | 应用级密钥 | 全场景 | ≤4KB (低置信度)；键值清单未取证 |
| `data/checkpoints/agent_threads.sqlite` | 本地 SQLite 单文件 | 按 `session_id`(=thread_id) 读写 | 检查点（`CheckpointConfig.sqlite_path`） | 全场景 | 实测单次恢复捞取 12 条检查点记录；单会话 MB 级 (低置信度) |
| `data/user_memory/{tenant}/{user_key}/` | 本地磁盘目录 | 折叠 / 归档读写 | L3 用户记忆（`L3MemoryConfig.root`） | 带 `user_id` 的会话 | 保留期 `retention_days=180`（域 1..3650）；单用户 KB~MB 级 (低置信度) |
| `data/gc_archive/sessions.jsonl` | 本地磁盘 JSONL | 按行追加 | GC 归档（`GcConfig.archive_path`） | 定时 03:00 / 启动期 | 只增不减；长期累积 GB 级风险 (低置信度) |
| 观测日志文件 | 本地磁盘 | 追加写 + 全文分析 | `infra/observability/core.py` | 全场景 | 分析样本含 1060 条 `httpx` 记录；单文件 MB~百MB (低置信度) |
| wiki 预算卡目录（`--vault-root` 下 `20_wiki` 的 gold/release/debug 三层） | 本地磁盘 | 离线批量读 | `infra/budget/policy_compiler.py:main()` | 离线预算种子回编译 | 当前 debug 层有效卡 1 张（`sample_size=4`）；KB 级 |

## 1.3 环境&配置输入

| 变量/配置Key | 作用模块 | 数据类型 | 变更影响范围 | 关联场景 |
|---|---|---|---|---|
| `AGENT_CONFIG_PATH` | 配置加载入口 | 字符串路径 | 指向全部配置面；改错即启动失败 | 全场景 |
| `PYTHONUTF8=1` | 宿主启动脚本 | 布尔开关 | 中文字符串/路径编码，影响日志与文件名校验 | 全场景 |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | LLM 客户端 | 字符串 | 仅补空不覆盖显式配置值；缺失即 LLM 不可用 | 全场景 |
| `GIT_EXECUTABLE` / `GIT_BIN` | `infra/tools/git_tools.py` | 字符串路径 | 全部 git 工具调用可用性 | 长程任务 |
| `GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=never`、`GIT_ASKPASS=""`、`SSH_ASKPASS=""` | `infra/tools/git_tools.py` | 布尔/空串 | 无 TTY 环境是否挂死等待凭据 | 长程任务 |
| `max_rounds`（8/10/16）、`max_step_relays`（2/2/3）、`max_replans`（0/2/3）、`max_concurrency`（2/4/6） | 预算解析链 | 整数档位 | 单步轮次、接力棒数、重规划次数、并行 step 数 | 全场景 |
| `recursion_per_round=4` | `infra/deepagent/runner.py` | 整数 | 硬递归上限 = `max_rounds × 4`（16→64、24→96、48→192） | 全场景 |
| `max_context_bytes=49152`、`max_probe_obs_chars=3000`、`memory_recall_top_k=5` | 上下文装配 / 召回 | 字节 / 字符 / 条数 | 上下文体积配额、探测观测截断、每轮召回条数 | 全场景 |
| `CheckpointConfig.backend`（`sqlite`/`memory`）、`sqlite_path` | 检查点 | 枚举 / 路径 | 断点恢复是否可用 | 全场景 |
| `L3MemoryConfig.enabled` / `salt` / `retention_days=180` / `fold_cron=03:00` | L3 记忆 | 布尔 / 串 / 整数 | 用户级记忆可写性、目录命名空间、归档窗口 | 带 `user_id` 场景 |
| `ServerConfig.port=8000` / `workers`（1..64） / `request_timeout_seconds=60.0` | HTTP 服务 | 整数 / 浮点 | 并发进程数（内存线性放大）、单请求超时 | 全场景 |

## 1.4 消息队列/定时事件输入

> **未发现 MQ / 消息中间件依赖**（无 Kafka/RabbitMQ 客户端）；定时输入为**进程内 cron 触发**，无消息体。

| Topic/定时Cron | 消息体结构 | 消费模块 | 单次批量条数 | 关联场景 |
|---|---|---|---|---|
| `GcConfig.cron`（默认 `03:00`） | 无（进程内定时） | 历史会话回收归档（声明于 `config/persistence_budget.py`，调度实现入口本轮未取证） | 单次批量 = 超期会话全集（条数上限未取证） | [[repos/Langgraph/usecases/长程任务执行与滚动接力]] |
| `L3MemoryConfig.fold_cron`（默认 `03:00`） | 无 | L3 事实折叠 | 单次批量 = 用户级事实全集（条数上限未取证） | 带 `user_id` 场景 |
| 启动期一次性触发（`GcConfig.on_startup`、`fold_on_startup`） | 无 | 同上两者 | 同上 | 全场景 |

# 2 模块核心关注资源 Focus Resource

## 2.1 数据库资源（SQLite 嵌入式检查点库）

### 2.1.1 分模块数据库占用清单

| 模块名称 | 数据表 | 操作类型(读/写/读写) | 核心SQL行为 | 单次执行IO开销 | 资源优先级(高/中/低) | 关联场景 |
|---|---|---|---|---|---|---|
| 线程检查点（Checkpoint） | `agent_threads.sqlite`（表名未取证） | 读写 | 按 `session_id`(=thread_id) 追加检查点、`load_checkpoints` 捞已完成的 `step_id` | 每 step 1 次写 (低置信度)；实测恢复一次捞 12 条记录 | 高 | 全场景 |
| 断点恢复 / 滚动接力 | 同上 | 读 | 恢复后跳过已完成 `step_id`，直接从断点后一步派发 | 单次读 ≤ 已完成 step 数（实测 12） | 高 | [[repos/Langgraph/usecases/长程任务执行与滚动接力]] |

### 2.1.2 数据库资源瓶颈汇总

1. **单文件承载全部线程**：`agent_threads.sqlite` 是唯一持久检查点载体，`backend` 切 `memory` 即失去恢复能力；并发写集中于同一文件（`max_concurrency` 最高 6）(低置信度：未见 WAL/连接池出处)。
2. **写入频次与轮次成正比**：每 step 一次写，单步最多 4 棒 × 16 轮 → 单步写放大；长程任务实测 2925s / 190 次写盘。
3. **清理依赖定时**：回收只在 `on_startup` 与 `cron=03:00` 触发，关闭启动期回收后历史会话堆积。

## 2.2 缓存资源（进程内记忆，无 Redis/Memcache）

> **未发现 Redis / Memcache 依赖**；等价缓存为**三层记忆**：会话级 `runtime_memory/{session_id}`、基线快照、L3 用户画像折叠。

| 模块 | Key前缀 | 操作类型 | 过期策略 | 内存占用预估 | 优先级 |
|---|---|---|---|---|---|
| 会话级工作记忆（`memory__store_note` 引用卡） | `{session_id}/{tier}/information/` | 读写 | 会话结束 / GC 归档回收 | 单卡 KB 级（知识卡实测 1~30KB 文本）(低置信度) | 高 |
| 基线快照（imprint legacy） | `BASELINE_SNAPSHOT_PREFIX` | 读写 | 按 `risk_profile` 时效衰减（默认 `PARAMETRIC_DYNAMIC`），过期分支被 `reinject_baseline` 剔除 | 单快照 KB 级 (低置信度) | 高 |
| 每轮 RAG 上下文（`rag_context`） | 每轮重建 | 写 | 单轮有效，下一轮重建 | **硬配额 `max_context_bytes=49152`（48KB）** | 高 |
| L3 用户画像折叠（`user_profile['l3_facts']`） | `(tenant_id, user_id)` | 读写 | `retention_days=180`（域 1..3650），同 `fact_key` 以最新为准 | 单用户 KB~MB 级 (低置信度) | 中 |

## 2.3 本地硬件资源（内存/磁盘/CPU）

### 内存占用
- 高内存消耗场景：**每轮上下文装配**（`rag_context` + 基线快照 + 记忆召回 5 条，硬配额 48KB/轮）；工具输出回注（diff 上限 12000 字符、show 上限 20000 字符、log 上限 100 行）
- 峰值内存阈值：运行期 profiling 数据未取证；按 `workers`（域 1..64）线性放大推算单进程 < 512MB (低置信度)
- 上下文硬配额：`max_context_bytes=49152` 字节/轮，超限触发 offload/nudge

### 磁盘IO
- 高频写目录：`data/checkpoints/`（每 step 一次写）、`data/user_memory/`（每次记忆写入/折叠）、`data/gc_archive/sessions.jsonl`（按行追加）
- 大文件读写场景：观测日志全文分析；`sessions.jsonl` 归档累积
- 实测写盘量：单个长程任务写 190 个文件（4 轮观测 4 → 45 → 79 → 190 递增）

### CPU消耗
- 耗CPU逻辑：token 级上下文装配与字节配额统计、SSE 帧序列化（`StreamEvent.to_sse_frame()`，每 token 一帧）、日志全文分析与按 logger 主体分层统计、git diff 解析与截断
- **未发现**加密、压缩、大文件解析类重 CPU 逻辑

## 2.4 第三方网络资源（外部API）

| 第三方服务 | 调用接口 | 网络开销 | 超时阈值 | 并发限制 |
|---|---|---|---|---|
| LLM 网关（OpenAI 兼容） | `/chat/completions` | 中：单次 1~64KB，实测单任务 1060 次往返 | `LLMProfileConfig.timeout_seconds=15.0`、`max_retries=2`（域 0..5） | **未发现出处**：代码中未检索到 LLM 侧并发/限流约束，仅间接受 `max_concurrency`（最高 6）约束 (低置信度) |
| git 远端 | clone / pull / push | 中：受 diff 截断 12000 字符约束 | 本地 30s、远程 120s | 未发现并发控制；push 需人工审批（`_REQUIRE_APPROVAL_FOR_PUSH=True`） |
| 外部 Node 进程（MCP / 工具链） | `IntegrationConfig.node_executable="node"` 启动 | 低 | 未取证 | 未取证 |

# 3 资源开销与瓶颈汇总

## 3.1 单场景资源峰值开销汇总

| 场景文件 | 峰值内存 | 单次DB IO次数 | 网络请求数 | 磁盘读写量 | 主要瓶颈资源 |
|---|---|---|---|---|---|
| [[repos/Langgraph/usecases/单轮问答请求处理]] | 上下文字节配额 48KB/轮 + 基线/记忆快照；单轮进程内 <64MB (低置信度) | 检查点写 1~2 次 | LLM ≤3 次（1 次 + 重试 2） | 检查点 1 次写 | LLM 网关往返时延（上界 15.0s × 3 = 45s） |
| [[repos/Langgraph/usecases/流式问答请求处理]] | 同单轮 + SSE 帧缓冲，峰值 <8MB (低置信度) | 检查点写 1~2 次 | LLM ≤3 次 | 输出 SSE 帧 10~1000 帧 | 单连接 `request_timeout_seconds=60.0`s + token 级帧序列化 CPU |
| [[repos/Langgraph/usecases/长程任务执行与滚动接力]] | 每棒 48KB 上下文 × 轮次，外加工具输出 12000 字符/次 | 检查点每 step 1 写（实测恢复捞 12 条） | 实测 1060 次 LLM 往返 | 实测 190 个文件写盘 / 2925s 墙钟 | LLM 调用次数（1060）+ 硬递归上限（64/96/192）+ 单步 48 轮上限 |
| 运维观测巡检与报告（`api/ops_router.py`） | 报告体积 MB 级 (低置信度) | 读 1~n 次检查点/记忆文件 | 0 | 读观测日志 MB~百MB (低置信度) | 观测日志全文读与响应体积 |

## 3.2 全局资源风险点

1. **外部 LLM 调用无独立并发/限流约束**：`max_concurrency=6` 只约束同轮并行 step，§2.4 未见 LLM 侧限流出处 → 6 路并行 × 每路最多 3 次往返 = 单轮最多 18 次在途请求（推算，低置信度）。
2. **归档与日志只增不减**：`sessions.jsonl` 按行追加、观测日志全量可读；清理仅由 `cron=03:00` 与 `on_startup` 两条路径触发（§1.2/§1.4），关闭启动期回收即持续累积。
3. **配置资产无备份覆盖**：`policy_compiler --output` 直接覆盖 `config/budget_policy.json`，未见 `--dry-run`/备份机制（§1.2 + CLI，需 git 回滚兜底）。
4. **单文件检查点成为唯一依赖**：全部线程检查点落 `agent_threads.sqlite`，`backend` 切 `memory` 即丢失断点恢复（§2.1）。
5. **资源闸门集中在两个硬上限**：上下文 49152 字节/轮 与 会话 12000s 硬上限；任一被调大且未同步折算硬递归上限（`max_rounds × recursion_per_round`）即失去止损，实测后果为硬崩溃（12 次 / 6 次）。
6. **对外 HTTP 面无限流出处**：5 条路由未取证到鉴权/限流依赖（§1.1），单实例 `workers` 默认未取证、域上限 64，无保护时易被放大为 LLM 调用风暴。
7. **一次性全量读取**：6 个配置 JSON 与 wiki 预算卡在启动期/编译期全量读入，卡数量增长后无分页或流式处理（§1.2，低置信度）。

## 相关页面

- 容量/性能硬约束数值 → [[repos/Langgraph/constraints#4. 规格约束]]
- 可配置项与配置加载 → [[repos/Langgraph/specifications]]
- 持久化与记忆对象 → [[repos/Langgraph/data-models]]
- 外部依赖与超时 → [[repos/Langgraph/api-depend]]
- 对外接口面 → [[repos/Langgraph/api-surface]]
- 人机/运维接口 → [[repos/Langgraph/human-interfaces]]
