---
title: Langgraph 外部接口依赖
type: api-depend
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/app/llm_factory.py
  - repos/Langgraph/config/system_config.py:LLMProfileConfig
  - repos/Langgraph/config/system_config.py:ServerConfig
  - repos/Langgraph/config/system_config.py:IntegrationConfig
  - repos/Langgraph/config/system_config.py:get_llm_profile()
  - repos/Langgraph/config/persistence_budget.py:CheckpointConfig
  - repos/Langgraph/config/persistence_budget.py:L3MemoryConfig
  - repos/Langgraph/config/persistence_budget.py:GcConfig
  - repos/Langgraph/infra/tools/git_tools.py
  - repos/Langgraph/infra/param_binding.py:bind_kwargs()
  - repos/Langgraph/components/planning/relay_handler.py
  - repos/Langgraph/schemas/recovery.py:FailureContext
  - repos/Langgraph/schemas/recovery.py:RecoveryOutcome
  - repos/Langgraph/requirements.txt
confidence: medium
status: active
---

# Langgraph 外部接口依赖

> 本仓是一个**对外只暴露 HTTP、对内重度外依赖**的 Agent 运行时：核心链路依赖 LLM 供应商 API、Qdrant 向量库、SQLite 检查点、MCP 外部工具，以及宿主机的 `node` / `git` 可执行文件；任一依赖失效都会表现为「意图/规划/回复降级」或「断点恢复与记忆链路降级」。

## 外部接口依赖

| 依赖对象 | 协议 | 调用入口 | 关联契约 | 失败影响 |
|---|---|---|---|---|
| LLM 供应商 API（`provider ∈ {openai, anthropic, deepseek, vllm, azure}`） | HTTPS（httpx，`bypass_proxy=True`） | `app/llm_factory.py`、`config/system_config.py:get_llm_profile()` | [[global/contracts/LLM模型调用契约]] | 意图识别、规划、回复生成全部失败 → 走异常恢复层：`FailureContext` → `RecoveryOutcome`，重试预算耗尽后返回 `fallback_message` |
| Qdrant 向量库 | HTTP/gRPC（`qdrant-client`） | 内建知识检索链路（`internal_knowledge` 配置域） | 无独立契约页（对端向量库未 ingest，字段级契约未取证） | 知识召回为空 → `rag_context` 缺失，回答退化为纯通用对话（不阻断主链路） |
| SQLite 线程检查点 | 本地文件（`aiosqlite`、`langgraph-checkpoint-sqlite`） | `config/persistence_budget.py:CheckpointConfig.opener_params()`、`resolved_sqlite_path()` | — | 断点/接力恢复失效，`session_id` 与 `thread_id` 的映射断裂，只能从头执行；后端需退回 `memory` |
| MCP 外部工具服务 | `langchain-mcp-adapters>=0.1.0`（stdio / HTTP 传输） | 集成配置域（`integrationagent.json`、`IntegrationConfig`） | — | MCP 外部工具无法挂载（单点容错：单个服务失败不阻断其余工具与主对话链路） |
| 宿主机 `node` 可执行文件 | 本地子进程 | `IntegrationConfig.node_executable`（默认 `"node"`） | — | 依赖 Node 的 MCP / 工具链能力整体不可用 |
| 宿主机 `git` 可执行文件 | 本地子进程 | `infra/tools/git_tools.py`（`GIT_EXECUTABLE` / `GIT_BIN` 注入路径） | — | git 类工具不可用；若未注入非交互环境变量，凭据提示会让子进程在无 TTY 环境下挂死至超时 |
| 本地文件系统（L3 用户级记忆） | 文件 IO | `config/persistence_budget.py:L3MemoryConfig`（root=`./data/user_memory`） | — | 用户级 L3 事实读写失败 → 跨会话长期偏好丢失（按复合身份键 `(tenant_id, user_id)` 归并） |
| 本地文件系统（GC 归档） | 文件 IO（jsonl） | `config/persistence_budget.py:GcConfig`（archive_path=`./data/gc_archive/sessions.jsonl`，cron=`03:00`） | — | 历史会话/印记无法归档，磁盘持续增长 |
| 本地 embedding 计算（`sentence-transformers` + `tiktoken`） | 本地计算（无网络） | 内建知识检索链路 | — | 向量化失败 → 与 Qdrant 失效同表现：无召回、有 token 计费估算仍可用 |

## 调用约束

**超时（两级 + 全局）**
- LLM：`LLMProfileConfig.timeout_seconds = 15.0`
- HTTP 服务：`ServerConfig.request_timeout_seconds = 60.0`
- 会话总时长硬上限：12000s（超出即强制终止，实测曾浪费 128.9 分钟后才被截断）
- git 子进程：本地 30s、远程 120s

**重试**
- LLM 层：`LLMProfileConfig.max_retries = 2`（取值域 0..5）
- 恢复层：`FallbackPlan.retry_budget`（0..3）+ `FailureContext.retry_count` 计数
- 硬递归层：`recursion_limit = max_rounds × recursion_per_round`（16→64、24→96、48→192），必须高于软熔断阈值，否则硬中断先于接力触发

**幂等与顺序**
- `session_id` 直接充当 LangGraph `thread_id`，同 session 复用检查点并跳过已完成 `step_id`（天然幂等恢复）；**`user_message` 无幂等键出处**（未发现去重机制）
- 装配期参数绑定顺序：`bind_kwargs()` 按目标签名裁剪候选 kwargs，`**kwargs` 目标全量透传、`inspect.signature` 失败则退化为全量透传
- 接力顺序：`relay_count > max_step_relays` 才熔断，即单步最多 `max_step_relays + 1` 棒

**认证与凭据**
- 环境变量 `OPENAI_API_KEY` / `OPENAI_BASE_URL` **仅补空不覆盖**配置中的显式值
- `config/.env` 与仓库根 `.env` 受安全规则保护（拒读），键值内容未取证 → `confidence: low`
- git 侧强制非交互：`GIT_TERMINAL_PROMPT=0`、`GCM_INTERACTIVE=never`、`GIT_ASKPASS=""`、`SSH_ASKPASS=""`，`push` 需人工审批

**环境与路径解析**
- 环境变量覆盖前缀：`SERVER_*`、`KNOWLEDGE_*`；**相对路径按当前工作目录（CWD）解析**，故 `AGENT_CONFIG_PATH` 默认 `config/agent_settings.json` 依赖从项目根启动

**配置解析容错**
- `get_llm_profile(role)` 未命中角色直接抛 `KeyError`（无兜底 profile）
- 配置共 10 个域：`server` / `llm_profiles` / `intent_recognition` / `internal_knowledge` / `planning` / `agent_workspace` / `exception_handling` / `integration` / `execution_budget` 及持久化相关域

**限流与版本兼容**
- **未发现限流出处**（`confidence: low`）
- `requirements.txt` 共 22 项依赖且**无版本上限 pin**（如 `fastapi`、`langgraph`、`pydantic` 均裸写）→ 上游大版本升级即为破坏性风险；其中 `fastapi` / `langgraph` / `pydantic` 为导入期硬依赖，缺失即进程起不来

**失败影响矩阵的可信度说明**
- 上表「失败影响」列中，LLM / Qdrant / Node / git / L3 的失败表现为**按依赖职责推断**（未逐条做断网实测），故整页 `confidence: medium`；`qdrant-client`、`pillow`、`pyyaml` 的实际调用点仅部分取证（`pillow` 疑无调用点）

## 相关流程

- 跨边界数据流的深挖页由 deep-dive 阶段生成，届时回链本页（计划落点：`repos/Langgraph/flows/{主题}/跨边界数据流`）。
- 外部依赖相关的硬性规则与违反后果见 [[repos/Langgraph/constraints]]。
- 被这些依赖支撑的对外接口见 [[repos/Langgraph/api-surface]]；被消费的数据结构见 [[repos/Langgraph/data-models]]。
- 仓级分层与装配顺序见 [[repos/Langgraph/architecture]]、[[repos/Langgraph/overview]]。
