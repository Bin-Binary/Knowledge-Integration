---
title: 韧性聊天模型包装
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
confidence: low
status: active
---

# 接口：韧性聊天模型包装
> 对外面是**与 LangChain chat 模型一致的调用契约**（`ResilientChatModel` 构造 + 生成/流式方法），差异只在韧性语义。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `ResilientChatModel` 构造 | 类构造器，签名待核 | 包装底层模型并设定重试/续推策略 | 底层 chat 模型实例、重试上限、续推开关 | 韧性模型实例 | — |
| 生成方法（非流式） | 遵循 chat 模型 `_generate(messages, ...)` 协议 | 完成一次带韧性的补全 | 消息序列、停止条件、调用参数 | `ChatResult` | — |
| 流式方法 | 遵循流式协议（若实现） | 流式输出并保持韧性语义 | 消息序列、调用参数 | 增量块 | — |
| 装配期取用 | `DeepAgentRuntimeFactory.build_worker()` 内构造 | 把本包装接入 agent 运行时 | `DeepWorkerSpec` | 运行时对象中的模型 | — |

> 重入约束：包装实例应在一次运行内复用；重试计数必须按「单次生成调用」维度重置，不跨请求累计。详见 [[repos/infra/submodules/韧性聊天模型包装/constrains]]。

## 调用方
- 本仓：[[repos/infra/submodules/运行时工厂与执行器/overview]]（装配 `create_deep_agent()` 时作为模型传入）
- 本仓：[[repos/infra/flows/请求执行流/主干流程]]（图内每个 LLM 轮次）
- 本仓：[[repos/infra/submodules/模型灾备切换中间件/overview]]（作为被包裹的内层调用目标）
