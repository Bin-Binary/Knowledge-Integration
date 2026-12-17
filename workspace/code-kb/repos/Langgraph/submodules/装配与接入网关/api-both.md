---
title: 装配与接入网关
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/app/application.py:AgentApplication.from_config_files()
  - repos/Langgraph/app/application.py:AgentApplication.invoke_turn()
  - repos/Langgraph/app/application.py:AgentApplication.ainvoke_turn()
  - repos/Langgraph/app/application.py:AgentApplication.astream_turn()
  - repos/Langgraph/app/application.py:AgentApplication.bind_checkpointer()
  - repos/Langgraph/app/assembly/registry.py:ContainerAssemblyRegistry.run_all()
  - repos/Langgraph/api/server.py:chat_turn_endpoint()
  - repos/Langgraph/api/server.py:chat_stream_endpoint()
confidence: high
status: active
---

# 接口：装配与接入网关
> 对外同时提供 Python 门面（`AgentApplication`）、装配扩展点（`register_stage`）与 HTTP/SSE 接入面三层接口。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `AgentApplication.from_config_files(...)` | 类方法（工厂） | 读配置、跑五阶段装配、构建并编译双图，返回可直接使用的门面实例 | 配置文件路径/配置来源（详见 `app/application.py`） | `AgentApplication` 实例 | [[repos/Langgraph/api-surface]] |
| `AgentApplication.invoke_turn(...)` | 同步方法 | 执行一轮同步对话，进入主控图 | 会话与用户输入 | 本轮结果 | [[repos/Langgraph/data-models]] |
| `AgentApplication.ainvoke_turn(...)` | `async def` | 异步一轮对话，供 HTTP 端点复用 | 同上 | 本轮结果 | [[repos/Langgraph/data-models]] |
| `AgentApplication.astream_turn(...)` | 异步生成器 | 一轮对话的 SSE 事件流；内部并发 `_pump_graph` 与 `_pump_progress` 两路泵 | 同上 | 事件流（进度事件 + token/tool 事件） | [[repos/Langgraph/api-surface]] |
| `AgentApplication.bind_checkpointer(saver)` | 方法（幂等绑定） | 把外部 `BaseCheckpointSaver` 绑定到门面，避免 import 期副作用 | `BaseCheckpointSaver` | `None` | [[repos/Langgraph/submodules/运行时治理与持久化/overview]] |
| `ContainerAssemblyRegistry.register_stage(name, priority)` | 装饰器 | 注册装配阶段，供运行时按 priority 升序执行 | 阶段名、优先级 | 原函数 | — |
| `ContainerAssemblyRegistry.run_all(ctx)` | 类方法 | 依次执行全部已注册阶段，向 `ctx.services` 填充对象 | `AssemblyContext` | `None`（副作用在 `ctx.services`） | — |
| `GET /health` | HTTP GET（`@router.get`） | 进程与依赖健康检查 | — | 健康状态 JSON | [[repos/Langgraph/api-surface]] |
| `POST /v1/agent/chat` | HTTP POST，`response_model=ChatTurnResponse` | 非流式一轮问答，内部走 `ainvoke_turn` | 请求体（会话/输入） | `ChatTurnResponse` | [[repos/Langgraph/api-surface]] |
| `POST /v1/agent/chat/stream` | HTTP POST + SSE `StreamingResponse` | 流式问答，转发 `astream_turn` 事件流 | 请求体（会话/输入） | `text/event-stream` | [[repos/Langgraph/api-surface]] |
| `GET /v1/ops/observability/inspect` | HTTP GET（`api/ops_router.py`） | 运行期可观测性快照查看 | 查询参数 | 快照 JSON | [[repos/Langgraph/api-surface]] |
| `GET /v1/ops/observability/report` | HTTP GET（`api/ops_router.py`） | 可观测性报告导出 | 查询参数 | 报告内容 | [[repos/Langgraph/api-surface]] |

> 说明：门面另含内部方法 `_atrim_history`、`_prepare_turn`、`_aprepare_turn` 与流式泵 `_pump_graph`/`_pump_progress`，属实现细节，不计入对外接口。

## 调用方
- 本仓：[[repos/Langgraph/flows/服务进程启动与双图装配/主干流程]]（`main.py`/`bootstrap.py`/`api/server.py` 调用 `from_config_files`；lifespan 调用 `bind_checkpointer`）。
- 本仓：[[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程]]、[[repos/Langgraph/flows/SSE流式问答与事件泵/主干流程]]。
- 本仓外部调用方：HTTP 客户端（对话与运维端点）。
- 数据模型与请求/响应结构见 [[repos/Langgraph/data-models]]；网关约束见 [[repos/Langgraph/submodules/装配与接入网关/constrains]]。
