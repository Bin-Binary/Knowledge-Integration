---
title: 横切治理中间件 · 接口
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/middlewares/deepagent_bridge.py
  - sources/infra/middlewares/context_window.py
  - sources/infra/middlewares/telemetry.py
  - sources/infra/middlewares/tool_sanitizer.py
confidence: medium
status: active
---

# 接口：横切治理中间件
> 对外暴露四个中间件类（均遵循同一拦截协议），由装配层按清单实例化并串联。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `deepagent_bridge` | 中间件类（协议桥） | 转换第三方与内部中间件协议 | 请求上下文、下一层 callable | 转换后的调用链 | [[repos/infra/api-depend]] |
| `context_window` | 中间件类 | 历史消息窗口折叠与预算控制 | 消息序列、窗口参数 | 折叠后消息序列 | — |
| `telemetry` | 中间件类 | trace/session 打点、组件状态上报 | 请求上下文 | 原样透传 + 副作用打点 | [[repos/infra/api-surface]] |
| `tool_sanitizer` | 中间件类 | 工具调用入参清洗/脱敏 | 工具调用请求 | 清洗后请求 | — |

## 调用方

- 装配侧：[[repos/infra/submodules/子智能体装配与中间件链/overview]]（按 spec 清单实例化并排布洋葱序）。
- 运行侧：[[repos/infra/submodules/运行时工厂与执行器/overview]]（每轮模型/工具调用经过该链）。
- 观测侧：`observability.py` 提供 `contextvars` 与脱敏能力（见 [[repos/infra/architecture]]）。

## 顺序与并发（要点）

- 顺序敏感：桥接应位于最外层以保证协议转换先于业务拦截（低置信度，待核对装配清单）。
- 中间件应保持无实例级可变状态，以便同一 worker 内并发安全（低置信度：未逐一核对）。
