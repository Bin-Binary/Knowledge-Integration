---
title: LLM 模型调用契约
type: contract
created: 2026-12-17
updated: 2026-12-17
repo: global
sources:
  - repos/Langgraph/app/llm_factory.py
  - repos/Langgraph/config/system_config.py:LLMProfileConfig
  - repos/Langgraph/config/system_config.py:get_llm_profile()
  - repos/Langgraph/schemas/recovery.py:FailureContext
  - repos/Langgraph/schemas/recovery.py:RecoveryOutcome
  - repos/Langgraph/requirements.txt
confidence: medium
status: partial
contract-kind: http
producer: []   # 对端待 ingest：LLM 供应商 API（openai/anthropic/deepseek/vllm/azure），未在本工作区 ingest
consumer:
  - Langgraph
version: v1
---

# 契约：LLM 模型调用契约

> 边界种类 **HTTPS 外呼（模型推理 API）**；消息标识：按 `role` 选定 LLM profile 后发起的 chat/completion 请求；producer = 外部 LLM 供应商（**对端待 ingest**）→ consumer = Langgraph（故 `status: partial`）。

## 消息/接口标识

| 项 | 值 |
|---|---|
| 协议 | HTTPS（httpx 客户端），`bypass_proxy=True` 强制不走代理 |
| 调用入口 | `app/llm_factory.py`：`profile: LLMProfileConfig = sys_cfg.get_llm_profile(role)`（按 `role` 取 profile 后构造客户端） |
| 路由键 | `role`（业务角色名）；**未命中直接抛 `KeyError`，无兜底 profile** |
| 供应商枚举 | `provider ∈ {openai, anthropic, deepseek, vllm, azure}` |
| 依赖包 | `langchain-openai`、`langchain-core`、`httpx`（`requirements.txt` 共 22 项，**无版本上限 pin**） |
| 版本 | 本页 `version: v1`（配置域字段版本，非供应商 API 版本；供应商侧版本声明未取证） |

## Payload Schema

**出站 profile 关键字段（`LLMProfileConfig`）**

| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| `provider` | str | 是 | `openai`/`anthropic`/`deepseek`/`vllm`/`azure` | 供应商选择，决定客户端适配分支 |
| `model_name` | str | 是 | — | 模型标识（`app/llm_factory.py` 内直接读取 `get_llm_profile(role).model_name`） |
| `timeout_seconds` | float | 否 | 默认 `15.0` | 单次模型调用超时（与外层 `ServerConfig.request_timeout_seconds=60.0` 构成两级超时） |
| `max_retries` | int | 否 | `0..5`，默认 `2` | LLM 层重试次数；超出后交异常恢复层 |
| `bypass_proxy` | bool | 否 | 默认 `True` | 强制绕过系统代理 |
| 其余字段（采样参数、凭据字段名等） | — | — | **未逐一取证**（`confidence: low`） | 温度/最大 token/凭据字段的精确命名与默认值未取证 |

**入站失败语义（对端返回异常时本仓消费）**

| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| `FailureContext.failed_stage` / `category` / `retry_count` | — | 是 | `retry_count` 递增计数 | 记录失败阶段与类别，驱动恢复决策 |
| `RecoveryOutcome.is_recovered` / `recovered_data` / `fallback_message` / `action_taken` | — | 是 | — | 重试预算耗尽后 `fallback_message` 成为最终 `ChatTurnResponse.reply` |

> 凭据来源：环境变量 `OPENAI_API_KEY` / `OPENAI_BASE_URL` **仅补空、不覆盖**配置中的显式值；`config/.env` 与仓库根 `.env` 受安全规则保护（拒读），键值内容未取证。

## Producer

- 对端 = **外部 LLM 供应商 API**，未在本工作区 ingest → `producer` 留空，**不编造对端仓名**。
- 待接合记录落点：[[global/architecture/coverage]]（本页留痕见 `log.md`）。

## Consumer

- 消费方 = **Langgraph**：`app/llm_factory.py` 工厂 + 各 `role` 使用点。
  - 依赖清单与失败影响：[[repos/Langgraph/api-depend]]；配置域与预算：[[repos/Langgraph/submodules/配置与预算治理/overview]]。
  - 适配实现落点：[[repos/Langgraph/submodules/基础设施适配层/overview]]；失败恢复契约：[[repos/Langgraph/data-models]]（`FailureContext`/`RecoveryOutcome`）、[[repos/Langgraph/constraints]]。
  - 失败后的降级行为：走异常恢复层（`FailurePlan.retry_budget 0..3` → 重试 → 兜底 `fallback_message`），全链路影响见 [[repos/Langgraph/architecture]]。

## 接收方发现证据

- **工厂入口证据（高）**：`app/llm_factory.py` 内 `sys_cfg.get_llm_profile(role)`（构造客户端）与 `sys_cfg.get_llm_profile(role).model_name`（读取模型名）两处，是 role→profile 的唯一解析点。
- **配置权威证据（高）**：`config/system_config.py:LLMProfileConfig` / `get_llm_profile()`；共 10 个配置域（`server`/`llm_profiles`/`intent_recognition`/`internal_knowledge`/`planning`/`agent_workspace`/`exception_handling`/`integration`/`execution_budget` 及持久化域）。
- **失败路径证据（中）**：`schemas/recovery.py:FailureContext`、`RecoveryOutcome` 定义恢复上下文与结果；`FallbackPlan.retry_budget` 取值域 0..3。
- **对端侧无证据**：供应商侧 API 版本、限流响应头、错误码到 `FailureContext.category` 的映射均未取证（对端仓不可 ingest，本仓亦未见错误码映射表）。

## 使用该契约的流程

- 流程清单权威位置：[[repos/Langgraph/candidate-flow]]（意图识别、规划、回复生成类流程均由本契约支起）。
- deep-dive 后本节替换为 flows `#跨边界` 锚点双链；本轮不预置不存在的 flow 链接。
- **终检补链（Step #28）**：deep-dive 阶段已完成，「本轮不预置 flow 链接」的占位说明作废。本契约实际出现在以下流程页：
  - [[repos/Langgraph/flows/意图识别节点链路/主干流程|意图识别节点链路]]
  - [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程|主控状态图4+1拓扑与非流式单轮问答]]
  - [[repos/Langgraph/flows/池化通用子代理执行链/主干流程|池化通用子代理执行链]]
  - [[repos/Langgraph/flows/宏观规划与 DAG 并发编排执行/主干流程|宏观规划与 DAG 并发编排执行]]
- 相关业务域：[[global/domains/预算治理域]]、[[global/domains/规划编排域]]。
- 相邻契约：[[global/contracts/MCP工具调用契约]]（同为外呼依赖）、[[global/contracts/检查点持久化契约]]（预算与恢复状态的落盘侧）。

## 关联端到端场景（global use-cases · 反向链）

端到端被以下业务场景使用（与 `global/use-cases` 的引用关系双向可达）:

- [[global/use-cases/服务启动与对话入口就绪]]
- [[global/use-cases/单轮对话问答端到端]]
