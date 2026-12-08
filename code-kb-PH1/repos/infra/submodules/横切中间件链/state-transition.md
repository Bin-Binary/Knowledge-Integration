---
title: 横切中间件链 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/bridge.py
  - sources/infra/deepagent/middlewares/context_window.py:compact_tool_messages
  - sources/infra/deepagent/middlewares/telemetry.py
confidence: medium
status: active
---

# 状态迁移规则

结论先行：中间件链本身是无状态的，但它**为每一次工具调用定义了一组状态迁移**。理解这组迁移，就能判断"这次调用是在哪一步被拦下或被改写"。

## 状态定义（单次工具调用视角）

| 状态 | 语义 | 责任中间件 |
|---|---|---|
| `PROPOSED` | 模型给出工具调用（名称 + 参数） | 无（模型侧） |
| `CHECKED` | 已过准入裁决（允许）或被拒 | bridge |
| `SANITIZED` | 参数已归一（路径虚拟化等） | tool_sanitizer |
| `EXECUTED` | 工具已返回结果 | 工具本体 |
| `COMPACTED` | 长结果已裁剪，进入上下文 | context_window |
| `DENIED`（终态） | 被拒并返回原因给模型 | bridge |
| `OBSERVED` | 本次调用的埋点已落 | telemetry |

## 迁移图

```mermaid
stateDiagram-v2
    [*] --> PROPOSED
    PROPOSED --> CHECKED: 准入裁决
    CHECKED --> DENIED: 越权/未授权
    CHECKED --> SANITIZED: 参数归一
    SANITIZED --> EXECUTED: 工具执行
    EXECUTED --> COMPACTED: 超阈值裁剪
    EXECUTED --> OBSERVED: 未超阈值
    COMPACTED --> OBSERVED: 埋点
    DENIED --> [*]
    OBSERVED --> [*]
```

## 迁移规则

| 规则 | 说明 |
|---|---|
| 拒绝是终态 | `DENIED` 后不再执行、不再裁剪，直接以文本原因回到模型，由模型自行纠正 |
| 归一必然发生 | 只要进入 `SANITIZED`，路径类参数一定被改写；工具实现不需要再处理盘符 |
| 裁剪是条件迁移 | 仅在超过窗口阈值时进入 `COMPACTED`；阈值由构建期配置决定 |
| 埋点必达 | 无论 `COMPACTED` 还是直通，最终都会到 `OBSERVED`（除非观测未启用） |
| 无跨调用状态 | 每次工具调用都从 `PROPOSED` 重新开始，中间件不累积跨调用状态 |

## 压缩回路（长会话视角）

当一次 agent 轮次内的工具消息累积过多，`compact_tool_messages` 会把历史工具消息替换为摘要占位。该行为是**幂等**的：重复压缩已压缩消息不产生进一步信息损失（已压缩内容不再二次摘要）。

## 边界情况

- 工具抛异常：由工具层转成结果文本后继续走 `COMPACTED`/`OBSERVED`，不进入 `DENIED`；异常语义区分见 [[repos/infra/submodules/异常体系与声明式映射/state-transition]]。
- 观测未启用：跳过 `OBSERVED`，链路缩短但不改变其余迁移。
