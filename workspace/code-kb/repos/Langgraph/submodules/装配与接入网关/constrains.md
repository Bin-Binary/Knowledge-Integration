---
title: 装配与接入网关
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/app/container.py:_build_graph_middlewares()
  - repos/Langgraph/app/assembly/registry.py:ContainerAssemblyRegistry.register_stage()
  - repos/Langgraph/app/application.py:AgentApplication.bind_checkpointer()
  - repos/Langgraph/api/server.py:chat_stream_endpoint()
confidence: high
status: active
---

# 约束：装配与接入网关
> 组合根的四类硬约束：**装配方向单行**、**阶段优先级单调**、**接入层无业务**、以及一条当前源码下必然触发的签名缺陷。

## 需求约束（必须满足）
| 编号 | 约束 | 证据/来源 | 违反后果 |
|---|---|---|---|
| R1 | 全仓只有 `app/` 与 `api/` 允许 `new` 具体实现并 import 全部子模块；其它子模块不得反向 import `app/` | `app/assembly/stages/*` 的 import 面；`infra/**` 不 import `app/**` | 循环依赖、组合根失效 |
| R2 | 对外只暴露三层接口：门面 `AgentApplication`、装配扩展点 `register_stage`、HTTP/SSE 路由 | `app/application.py`、`api/server.py` | 业务逻辑漏到接入层 |
| R3 | 流式问答必须以 SSE 增量返回，不得缓冲整轮后一次性返回 | `api/server.py:chat_stream_endpoint()` + `astream_turn()` 双泵（`_pump_graph`/`_pump_progress`） | 首字延迟退化、心跳丢失 |
| R4 | checkpointer 必须支持外部延迟绑定，禁止在 import 期创建持久化副作用 | `bind_checkpointer()` 与 `infra/checkpoint/deferred.py` | 测试/多实例下状态串扰 |

## 实现约束
| 编号 | 约束 | 说明 |
|---|---|---|
| I1 | 每个装配阶段用 `@ContainerAssemblyRegistry.register_stage(name, priority)` 声明，`priority` 升序执行且须唯一 | 现有取值 10 / 20 / 30 / 35 / 40；相同 priority 的执行顺序不确定 |
| I2 | 阶段之间只通过 `ctx.services` 传值，键名即隐式契约 | 新增键须全局唯一，重命名即破坏下游 |
| I3 | 接入层不得直接操作图内部状态，只能通过门面方法 | `api/server.py` 只调 `ainvoke_turn`/`astream_turn` |
| I4 | 装配阶段中的配置覆盖必须显式、可追溯 | 例：`01_core_infra._route_catalog(ctx)` 用 `sys_cfg.execution_budget.defaults.router_min_confidence_threshold` 覆盖路由目录阈值 |
| I5 | 中间件链只允许在 `app/container.py:_build_graph_middlewares` 组装 | 两处调用点须与形参保持一致 |

## 已知缺陷与风险
| 编号 | 风险 | 证据 | 影响 | 置信度 |
|---|---|---|---|---|
| D1 | **`_build_graph_middlewares` 形参/实参不匹配**：函数只声明 4 个形参，仓库内两处调用却传入 `memory_recall_top_k=...` | `app/container.py` | 按当前源码启动装配即抛 `TypeError`；属高危阻断项，须修一处（加形参或去实参） | 高 |
| D2 | **SPEC 文档漂移**：`docs/spec` v3.1 引用的 `components/agents/knowledge_agent.py` 在仓库中不存在 | 仓库文件清单无该文件 | 照抄 SPEC 建页会产出幽灵模块；本知识库一律以源码为证据 | 高 |
| D3 | `services` 为弱类型 `dict`，无静态校验 | `AssemblyContext` 定义 | 键拼写错误在首次取用时才暴露，且可能表现为 `None` 而非报错 | 中 |

## 跨页引用
- 全仓横切约束见 [[repos/Langgraph/constraints]]；数据模型见 [[repos/Langgraph/data-models]]；接口面见 [[repos/Langgraph/api-surface]]。
