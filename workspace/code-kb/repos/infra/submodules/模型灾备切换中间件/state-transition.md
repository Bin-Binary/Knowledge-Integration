---
title: 模型灾备切换中间件
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/deepagent/spec.py
confidence: medium
status: active
---

# 状态迁移：模型灾备切换中间件
> 本单元存在**请求内**的模型选择状态机：一次 LLM 调用的处理在一个明确的状态序列上推进，状态仅在当前调用上下文内有效。

## 状态定义
| 状态 | 含义 | 进入条件 |
|---|---|---|
| `PRIMARY` | 正使用主模型调用 | 每次 LLM 调用起点 |
| `RETRYING` | 主模型 + 原地重发中 | 主模型返回瞬态可重发错误 |
| `FAILED_OVER` | 已切到备用模型 | 原地重发耗尽仍失败且配置了备用模型 |
| `ESCALATED` | 已上交异常映射层 | 备用模型也失败，或未配置备用模型 |
| `DONE` | 本次调用成功结束（终态） | 任一模型返回成功响应 |

## 迁移表
| 当前状态 | 事件 | 目标状态 | 副作用 |
|---|---|---|---|
| `PRIMARY` | 调用成功 | `DONE` | 无 |
| `PRIMARY` | 瞬态可重发错误 | `RETRYING` | 重发计数 +1 |
| `PRIMARY` | 永久性错误（鉴权/配额等） | `ESCALATED` | 直接上交，不重发 |
| `PRIMARY` | `GraphInterrupt` | `DONE`（透传） | 中断不被本层处理，原样上抛 |
| `RETRYING` | 重发成功 | `DONE` | 无 |
| `RETRYING` | 仍失败且达上限、有备用模型 | `FAILED_OVER` | 下文调用改用备用模型实例 |
| `RETRYING` | 仍失败且无备用模型 | `ESCALATED` | 上交异常 |
| `FAILED_OVER` | 调用成功 | `DONE` | 无 |
| `FAILED_OVER` | 仍失败 | `ESCALATED` | 上交异常 |
| `ESCALATED` | — | — | 终态，交由异常映射层产出 `DeepAgentExecutionError` |

## 迁移图
```mermaid
stateDiagram-v2
    [*] --> PRIMARY
    PRIMARY --> DONE: 成功
    PRIMARY --> RETRYING: 瞬态可重发错误
    PRIMARY --> ESCALATED: 永久性错误
    RETRYING --> DONE: 重发成功
    RETRYING --> FAILED_OVER: 达上限且有备用模型
    RETRYING --> ESCALATED: 达上限且无备用模型
    FAILED_OVER --> DONE: 备用成功
    FAILED_OVER --> ESCALATED: 备用失败
    DONE --> [*]
    ESCALATED --> [*]
```

> 置信度：中。状态名称与迁移条件依据中间件 failover 语义推断，与源码中真实计数器/枚举命名待 deep-dive 核对；若源码为隐式状态（无显式枚举），本图仍可作为行为契约使用。
