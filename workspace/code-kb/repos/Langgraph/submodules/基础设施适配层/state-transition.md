---
title: 基础设施适配层
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/infra/mcp/client_manager.py:McpClientManager
  - repos/Langgraph/infra/deepagent/pool.py:DeepAgentPool
  - repos/Langgraph/infra/llm/resilient_model.py:ResilientModel
  - repos/Langgraph/infra/event_bus/bus.py:AsyncEventBus
confidence: low
status: active
---

# 状态迁移：基础设施适配层
> 适配层没有统一业务状态机，而是**三类资源生命周期**（外部连接、子代理池、事件订阅）；本页按文件布局与调用方证据给出状态模型，**逐行实现体未全部取证（置信度偏低）**。

## ① 外部连接生命周期（MCP / 向量库）
```mermaid
stateDiagram-v2
    [*] --> 未构造
    未构造 --> 已构造: 装配阶段 03_tools 构造 McpClientManager
    已构造 --> 已连接: 建立客户端连接（可选依赖 langchain-mcp-adapters）
    已连接 --> 已就绪: 对外提供工具（并入 AggregatedToolRegistry）
    已构造 --> 降级空集: 可选依赖缺失（单点容错）
    已就绪 --> 降级空集: 单点连接失败
    已就绪 --> 已关闭: lifespan 退出回收
    降级空集 --> 已关闭: lifespan 退出
    已关闭 --> [*]
```
| 迁移 | 触发 | 影响 | 置信度 |
|---|---|---|---|
| 未构造 → 已构造 | 装配阶段创建管理器 | 尚未触碰外部系统 | 中 |
| 已构造 → 已就绪 | 连接成功并提供工具 | 工具表可见 MCP 工具 | 中 |
| 已构造/已就绪 → 降级空集 | **可选依赖缺失或连接失败** | 上层看不到该来源工具（静默降级，排障成本高） | 中 |
| 已就绪 → 已关闭 | 进程 lifespan 退出 | 释放连接 | 中 |

## ② 子代理池（`DeepAgentPool`）
```mermaid
stateDiagram-v2
    [*] --> 空闲
    空闲 --> 已租用: 收到子任务 spec
    已租用 --> 运行中: 克隆上下文/中间件后执行
    运行中 --> 空闲: 返回子任务结果（回收）
    运行中 --> 失败回收: 异常由外层恢复管线接管
    失败回收 --> 空闲
```
- 池的并发上限与并发语义由装配阶段与预算治理共同决定；**克隆而非共享**会话状态是硬约束（见 [[repos/Langgraph/submodules/基础设施适配层/constrains]]）。
- 置信度：中（池的"租用/回收"命名属推断，未读 `pool.py` 实现体）。

## ③ 事件订阅生命周期（`AsyncEventBus`）
| 状态 | 触发 | 说明 | 置信度 |
|---|---|---|---|
| 无订阅 | 装配前 | 事件无处投递 | 中 |
| 已注册 | 装配阶段 `20`/`30` 注册订阅者 | `components/internal_knowledge/bus_subscriber.py`、`components/reflection/subscriber.py` 挂载 | 中 |
| 派发中 | 业务发出事件（任务校验成功/预算反思/环境告警） | 异步回调执行 | 中 |
| 关停 | lifespan 退出 | 停止投递 | 中 |

## ④ 韧性调用的瞬时状态（`ResilientModel` 策略链）
- 单次结构化调用的状态：`初始调用 → 解析失败 → 策略链介入（备份切换/分块/重试/输出修链） → 成功或最终失败`；**每次调用独立、无跨调用状态**。
- 置信度：低（策略链实现体未取证，仅据 `infra/llm/strategies/*` 的文件布局与调用方证据）。

## 外部依赖
- 生命周期起点与终点由 [[repos/Langgraph/submodules/装配与接入网关/state-transition]] 的进程状态机统一驱动。
- 恢复接管见 [[repos/Langgraph/submodules/领域能力组件/overview]] 与 [[repos/Langgraph/flows/失败自愈与恢复重放回路/主干流程]]。
