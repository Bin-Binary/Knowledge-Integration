---
title: Langgraph 对外接口
type: api-surface
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/api/server.py:router
  - repos/Langgraph/api/ops_router.py:ops_router
  - repos/Langgraph/schemas/api.py:ChatTurnRequest
  - repos/Langgraph/schemas/api.py:ChatTurnResponse
  - repos/Langgraph/schemas/base.py:StreamEvent
  - repos/Langgraph/schemas/base.py:ImmutableSchema
  - repos/Langgraph/schemas/base.py:BoundaryRequestSchema
  - repos/Langgraph/main.py:start_server()
  - repos/Langgraph/schemas/__init__.py
  - repos/Langgraph/protocols/__init__.py
  - repos/Langgraph/graphs/__init__.py
  - repos/Langgraph/infra/param_binding.py:bind_kwargs()
  - repos/Langgraph/infra/deepagent_runtime.py
confidence: medium
status: active
---

# Langgraph 对外接口

> 本仓对外接口面 = **5 条 HTTP 路由**（3 条 Agent 对话 + 2 条运维可观测性，其中 1 条为 SSE 流式）+ **1 个进程启动入口** + **4 组 Python 包级导出面**；未发现 RPC / MQ / 事件总线类跨进程出口。

## 对外接口

| 接口/路由 | 协议 | 入参 | 出参 | 关联契约 | 说明 |
|---|---|---|---|---|---|
| `GET /health` | HTTP / JSON | 无 | 健康状态响应体（字段未逐一取证，低置信度） | — | `api/server.py:router`，`tags=["System"]`，探针用 |
| `POST /v1/agent/chat` | HTTP / JSON | `ChatTurnRequest`：`session_id`(1..128)、`user_message`(1..10000)、`user_profile`、`metadata`、`tenant_id`("default"，≤64)、`user_id`(None，≤128) | `ChatTurnResponse`（`response_model`）：`trace_id`、`session_id`、`latency_ms`、`intent?`、`route_decision?`、`reply?` | [[global/contracts/HTTP回合问答接口契约]] | 同步单轮对话；`ChatTurnRequest` 为 `BoundaryRequestSchema`（frozen + extra=ignore，容忍上游多余字段），`ChatTurnResponse` 为 `ImmutableSchema`（frozen + extra=forbid） |
| `POST /v1/agent/chat/stream` | HTTP / SSE（`StreamingResponse`） | 同上 `ChatTurnRequest` | `StreamEvent` 帧序列：`event ∈ {status, step, token, approval_required, done, error}` + `data: Dict`；增量块 `AgentToken.content` | [[global/contracts/SSE流式事件契约]]、[[global/contracts/人工审批挂起恢复契约]]（`approval_required` 帧） | 由 `schemas/base.py:StreamEvent.to_sse_frame()` 生成标准 SSE 帧；`approval_required` 事件对应高危操作审批流 |
| `POST /v1/ops/observability/inspect` | HTTP / JSON | 入参见 `api/ops_router.py`（handler 函数名未取证，低置信度） | 观测检查结果（字段未取证，低置信度） | — | `api/ops_router.py:ops_router`，`prefix="/v1/ops/observability"`、`tags=["Observability"]` |
| `GET /v1/ops/observability/report` | HTTP（`HTMLResponse`） | 无 | 可观测性报告 HTML | — | 同上 router，运维侧人工查看入口 |
| 进程入口 `main.py:start_server()` | 进程启动（uvicorn） | 环境变量 `AGENT_CONFIG_PATH`（默认 `config/agent_settings.json`） | 监听 `ServerConfig.port`（默认 8000） | — | Windows 宿主入口脚本内强制 `PYTHONUTF8=1`；`include_router` 亦可作为 ASGI 挂载面 |
| Python 导出面 `schemas`（30 符号） | Python API（包导出） | — | `ChatTurnRequest`/`ChatTurnResponse`/`StreamEvent`/`AgentToken`/`IntentResult`/`RouteDecision`/`FallbackPlan`/`FailureContext`/`RecoveryOutcome`/`ExecutionPlan` 等 | — | `schemas/__init__.py` 的 `__all__` 见「备注」缺口 |
| Python 导出面 `protocols`（20 个协议） | Python API（包导出） | — | 20 个 Protocol 出口，注释明示「严禁直接依赖具体实现类」 | — | `protocols/__init__.py` |
| Python 导出面 `graphs`（3 符号） | Python API（包导出） | — | 主图构建入口 `build_master_agent_graph()`、`MasterAgentState`、`extract_domain_context_from_state()` | — | `graphs/__init__.py`、`graphs/master_graph.py:build_master_agent_graph()` |
| Python 导出面 `infra/param_binding.py:bind_kwargs()` | Python API（函数） | `(target, candidates)` | 目标签名允许的 kwargs 字典 | — | 装配期参数自适应裁剪，供 `app/container.py` 使用 |
| Python 导出面 `infra/deepagent_runtime.py`（4 符号） | Python API（兼容门面） | — | 兼容门面符号，实际实现已拆至 `infra/deepagent` 子包 | — | 旧 import 路径保留，迁移后应指向子包 |

## 备注

- **已知导出缺口（文本事实 high / 设计意图 low，故整页 `confidence: medium`）**：`schemas/__init__.py` 的 `__all__` 列出 `FallbackTrigger`、`FailureCategory`，`protocols/__init__.py` 的 `__all__` 列出 `ToolCapableAgentProtocol`，但两个文件头都未 import 这些名字 → `from schemas import FallbackTrigger`、`from protocols import ToolCapableAgentProtocol` 与 `import *` 均会失败。
- **鉴权 / 限流**：5 条路由均未取证到鉴权与限流依赖（`api/middlewares.py` 未逐一取证）→ 未发现出处，`confidence: low`；生产部署需自行加网关。
- **版本**：路由前缀为 `/v1/agent`、`/v1/ops/observability`；服务端配置 `ServerConfig.port=8000`、`workers 1..64`、`request_timeout_seconds=60.0`、`enable_verbose_error_logs=False`（默认关闭详细错误日志）。
- **相关约束**：接口字段长度上限、超时与 SSE 枚举约束见 [[repos/Langgraph/constraints]]；下游 LLM / 向量库 / 检查点等外部依赖见 [[repos/Langgraph/api-depend]]；字段级结构定义见 [[repos/Langgraph/data-models]]。
- **仓级定位**：本接口面在整体分层中的位置见 [[repos/Langgraph/architecture]] 与 [[repos/Langgraph/overview]]。
