---
title: HTTP 回合问答接口契约
type: contract
created: 2026-12-17
updated: 2026-12-17
repo: global
sources:
  - repos/Langgraph/api/server.py:router
  - repos/Langgraph/schemas/api.py:ChatTurnRequest
  - repos/Langgraph/schemas/api.py:ChatTurnResponse
  - repos/Langgraph/schemas/base.py:BoundaryRequestSchema
  - repos/Langgraph/schemas/base.py:ImmutableSchema
  - repos/Langgraph/config/system_config.py:ServerConfig
  - repos/Langgraph/app/application.py
  - repos/Langgraph/main.py:start_server()
confidence: medium
status: partial
contract-kind: http
producer:
  - Langgraph
consumer: []   # 对端待 ingest：调用本接口的客户端/上游系统，未在本工作区 ingest
version: v1
---

# 契约：HTTP 回合问答接口契约

> 边界种类 **HTTP / JSON 同步请求-应答**；消息标识 `POST /v1/agent/chat`；producer = Langgraph 接入网关 → consumer = 外部调用方（**对端待 ingest**，故 `status: partial`）。

## 消息/接口标识

| 项 | 值 |
|---|---|
| 协议 | HTTP/1.1 + JSON（同步单轮请求-应答） |
| Route | `POST /v1/agent/chat` |
| 定义位置 | `api/server.py` 的 `router = APIRouter()`（无 prefix、`tags=["System"/"Agent"]` 由路由声明） |
| 请求模型 | `schemas/api.py:ChatTurnRequest`（`BoundaryRequestSchema` 子类：frozen + `extra=ignore`） |
| 响应模型 | `schemas/api.py:ChatTurnResponse`（`ImmutableSchema` 子类：frozen + `extra=forbid`），路由声明 `response_model=ChatTurnResponse` |
| 版本 | 路由前缀已含 `v1`；本页 `version: v1` |
| 服务端监听 | `ServerConfig.port`（默认 8000）、`workers 1..64`、`request_timeout_seconds=60.0` |
| 鉴权 / 限流 | **未发现出处**（`api/middlewares.py` 未取证，`confidence: low`）→ 生产部署需在网关侧补齐 |

## Payload Schema

**请求 `ChatTurnRequest`**

| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| `session_id` | str | 是 | 长度 1..128 | 会话标识；**同时充当 LangGraph `thread_id`**，是检查点续跑与幂等恢复的键（`config/execution_budget.py: thread.reuse=true`） |
| `user_message` | str | 是 | 长度 1..10000 | 本轮用户输入正文；**未发现幂等键/去重出处** |
| `user_profile` | 映射 | 否 | — | 调用方注入的用户画像，装配期折叠结果进入 `MasterAgentState.user_profile` |
| `metadata` | 映射 | 否 | — | 调用方透传的附加元数据 |
| `tenant_id` | str | 否 | 默认 `"default"`，长度 ≤64 | 租户标识；与 `user_id` 组成 L3 用户级记忆的复合身份键 |
| `user_id` | str \| null | 否 | 默认 `None`，长度 ≤128 | 用户标识；与 `tenant_id` 组成复合身份键 |

**响应 `ChatTurnResponse`**

| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| `trace_id` | str | 是 | — | 全链路追踪标识 |
| `session_id` | str | 是 | — | 回显会话标识 |
| `latency_ms` | 数值 | 是 | — | 本轮端到端耗时（毫秒） |
| `intent` | 对象 \| 缺省 | 否 | — | 意图识别结果（`schemas/decision.py:IntentResult` 系：`intent`/`confidence`/`slots`） |
| `route_decision` | 对象 \| 缺省 | 否 | — | 路由决策（`target_node`/`params`/`fallback_plan`） |
| `reply` | str \| 缺省 | 否 | — | 最终回复文本；失败场景退化为恢复层 `fallback_message` |

> **兼容性要点**：`ChatTurnResponse` 为 `extra=forbid` → 服务端**新增/改名响应字段属破坏性变更**，双端须同步升级；`ChatTurnRequest` 为 `extra=ignore` → 调用方新增字段被**静默丢弃而不报错**，属兼容但易踩坑。

## Producer

- 提供方 = **Langgraph**：接入网关路由 + 装配段。
  - 路由与进程入口：[[repos/Langgraph/api-surface]]；字段级模型：[[repos/Langgraph/data-models]]；取值与约束：[[repos/Langgraph/constraints]]。
  - 子模块落点：[[repos/Langgraph/submodules/装配与接入网关/overview]]（应用装配与门面）、[[repos/Langgraph/submodules/契约与协议层/overview]]（请求/响应 schema 与基类）。
- 本仓同时是回合语义的所有者：请求 → 主控状态图执行 → 响应回填，见 [[repos/Langgraph/overview]]、[[repos/Langgraph/architecture]]。

## Consumer

- 对端 = **调用本接口的客户端 / 上游系统**，未在本工作区 ingest → `status: partial`，`consumer` 留空，**不编造对端仓名**。
- 已登记为待接合边（记录落点：[[global/architecture/coverage]]，本页留痕见 `log.md`）；对端仓 ingest 后回来补全 `consumer` 与双向链，并翻回 `status: active`。
- 因对端缺失而**无法确认**的项：调用方鉴权方式、客户端重试/超时约定、`user_profile`/`metadata` 的真实填充方、`user_message` 的幂等去重责任方。

## 接收方发现证据

- **路由注册**：`api/server.py` 中 `@router.post("/v1/agent/chat", response_model=ChatTurnResponse)`；同文件另定义 `GET /health` 与 `POST /v1/agent/chat/stream`，即该 router 为 Agent 对话的唯一 HTTP 出口（运维接口在 `api/ops_router.py`，`prefix="/v1/ops/observability"`）。
- **校验点唯一**：FastAPI 以 `ChatTurnRequest` 作请求体类型、`response_model=ChatTurnResponse` 作出参模型 → 出入参校验集中于此，无第二处入口。
- **调用链证据**：`app/application.py` 以 `config = {"configurable": {"thread_id": session_id}}` 进入主图（`application.py` 内 `thread_id` 取自配置项），`main.py:start_server()` 启动 uvicorn 暴露该路由。
- **对端侧无证据**：对端仓未 ingest，未发现调用方侧客户端/解码器或注册表。

## 使用该契约的流程

- 流程清单权威位置：[[repos/Langgraph/candidate-flow]]（对应「主控状态图 4+1 拓扑与非流式单轮问答」类回合流程）。
- 落点约定：flows 六件套由 deep-dive 阶段产出，届时本节流程名将替换为其 `#跨边界` 锚点双链；本轮不预置不存在的 flow 链接。
- **终检补链（Step #28）**：deep-dive 阶段已完成，「本轮不预置 flow 链接」的占位说明作废。本契约实际出现在以下流程页：
  - [[repos/Langgraph/flows/服务进程启动与双图装配/主干流程|服务进程启动与双图装配]]
  - [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程|主控状态图4+1拓扑与非流式单轮问答]]
  - [[repos/Langgraph/flows/SSE流式问答与事件泵/主干流程|SSE流式问答与事件泵]]
- 相关业务域：[[global/domains/会话回合域]]、[[global/domains/主控状态图域]]。
- 相邻契约：[[global/contracts/SSE流式事件契约]]（流式变体通道）、[[global/contracts/人工审批挂起恢复契约]]（挂起/恢复分支）、[[global/contracts/检查点持久化契约]]（`session_id`→`thread_id` 的落盘侧）。

## 关联端到端场景（global use-cases · 反向链）

端到端被以下业务场景使用（与 `global/use-cases` 的引用关系双向可达）:

- [[global/use-cases/服务启动与对话入口就绪]]
- [[global/use-cases/单轮对话问答端到端]]
- [[global/use-cases/流式对话问答与人工审批挂起]]
