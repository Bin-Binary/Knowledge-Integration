---
title: SSE 流式事件契约
type: contract
created: 2026-12-17
updated: 2026-12-17
repo: global
sources:
  - repos/Langgraph/schemas/base.py:StreamEvent
  - repos/Langgraph/schemas/base.py:StreamEvent.to_sse_frame()
  - repos/Langgraph/api/server.py:router
  - repos/Langgraph/schemas/api.py:ChatTurnRequest
  - repos/Langgraph/app/application.py
confidence: medium
status: partial
contract-kind: event
producer:
  - Langgraph
consumer: []   # 对端待 ingest：消费 SSE 帧的前端/流式客户端，未在本工作区 ingest
version: v1
---

# 契约：SSE 流式事件契约

> 边界种类 **HTTP + SSE 事件流**；消息标识 `POST /v1/agent/chat/stream` 的 `event:`/`data:` 帧；producer = Langgraph 流式应答链路 → consumer = 流式客户端（**对端待 ingest**，故 `status: partial`）。

## 消息/接口标识

| 项 | 值 |
|---|---|
| 协议 | HTTP + Server-Sent Events（FastAPI `StreamingResponse`） |
| Route | `POST /v1/agent/chat/stream` |
| 入参模型 | `ChatTurnRequest`（与同步契约同构，见 [[global/contracts/HTTP回合问答接口契约]]） |
| 帧模型 | `schemas/base.py:StreamEvent`（`event: Literal[...]` + `data: Dict`） |
| 帧编码 | `StreamEvent.to_sse_frame()` 产出标准 SSE 帧 |
| 事件名（闭集） | `status` / `step` / `token` / `approval_required` / `done` / `error` |
| 版本 | 路由前缀含 `v1`；**新增事件名属协议破坏性变更**（`Literal` 闭集），双端须同步 |

## Payload Schema

| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| `event` | str（`Literal`） | 是 | `status`/`step`/`token`/`approval_required`/`done`/`error` | 帧类型；闭集枚举，未知值对端应忽略 |
| `data` | Dict | 是 | 自由字典 | 事件载荷（序列化进 `data:` 行） |
| `data.content`（`token` 帧） | str | `token` 帧必填 | — | 增量文本块，来自 `AgentToken.content` |
| `data`（`status`/`step`/`done`/`error` 帧） | Dict | 是 | **逐字段未取证** | 进度、步骤、收尾与错误载荷的具体字段未逐一取证（`confidence: low`） |
| `data`（`approval_required` 帧） | Dict | 是 | 见审批契约 | 审批挂起载荷，详见 [[global/contracts/人工审批挂起恢复契约]] |

> 现行证据只确认「事件名闭集 + `data` 为字典 + `token` 帧带 `content`」三件事；其余事件载荷字段属未取证区，使用方不应基于猜测做硬编码分支（`confidence: low`）。

## Producer

- 提供方 = **Langgraph**：流式应答链路（`app/application.py` 内产出 SSE 帧，其中挂起分支显式构造 `event="approval_required"` 帧）。
  - 接口面与幂等/超时约束：[[repos/Langgraph/api-surface]]、[[repos/Langgraph/constraints]]、[[repos/Langgraph/api-depend]]。
  - 子模块落点：[[repos/Langgraph/submodules/装配与接入网关/overview]]；帧结构定义：[[repos/Langgraph/submodules/契约与协议层/overview]]、[[repos/Langgraph/data-models]]。

## Consumer

- 对端 = **消费 SSE 帧的前端 / 流式客户端**，未在本工作区 ingest → `status: partial`，`consumer` 留空，**不编造对端仓名**。
- 待接合记录落点：[[global/architecture/coverage]]（本页留痕见 `log.md`）。
- 因对端缺失而**无法确认**的项：客户端断线重连策略（是否依赖 `Last-Event-ID`）、`token` 帧的渲染聚合责任、`error` 帧的展示与重试约定。

## 接收方发现证据

- **事件名闭集证据**：`schemas/base.py` 中 `StreamEvent.event: Literal["status","step","token","approval_required","done","error"]`。
- **帧编码证据**：`schemas/base.py:StreamEvent.to_sse_frame()` 为唯一帧编码实现，无第二处 SSE 拼帧逻辑。
- **路由证据**：`api/server.py` 的 `@router.post("/v1/agent/chat/stream")` 返回 `StreamingResponse`，入参同为 `ChatTurnRequest`。
- **对端侧无证据**：未发现调用方侧事件解码器/订阅注册表（对端仓未 ingest）。

## 使用该契约的流程

- 流程清单权威位置：[[repos/Langgraph/candidate-flow]]（对应「SSE 流式问答与事件泵」类流程）。
- deep-dive 阶段产出 flows 六件套后，本节流程名替换为 `#跨边界` 锚点双链。
- **终检补链（Step #28）**：deep-dive 阶段已完成，「本轮不预置 flow 链接」的占位说明作废。本契约实际出现在以下流程页：
  - [[repos/Langgraph/flows/SSE流式问答与事件泵/主干流程|SSE流式问答与事件泵]]
  - [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程|主控状态图4+1拓扑与非流式单轮问答]]
- 相关业务域：[[global/domains/会话回合域]]。
- 相邻契约：[[global/contracts/HTTP回合问答接口契约]]（同入参的同步通道）、[[global/contracts/人工审批挂起恢复契约]]（`approval_required` 分支）。

## 关联端到端场景（global use-cases · 反向链）

端到端被以下业务场景使用（与 `global/use-cases` 的引用关系双向可达）:

- [[global/use-cases/服务启动与对话入口就绪]]
- [[global/use-cases/流式对话问答与人工审批挂起]]
