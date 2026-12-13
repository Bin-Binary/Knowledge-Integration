---
title: 模型灾备切换中间件
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/deepagent/spec.py
  - sources/infra/exceptions.py
confidence: low
status: active
---

# 数据模型：模型灾备切换中间件
> 本单元**不落盘任何数据**；其数据模型是「模型调用请求 / 响应 / 失败上下文」三类内存对象。

## 数据模型清单
| 模型 | 性质 | 定义位置 | 用途 |
|---|---|---|---|
| 模型调用请求 | 内存对象（LangChain 消息序列 + 调用参数） | LangChain 契约 | 本层包装与重放的载荷 |
| 失败上下文 `FailureContext` | 内存对象 | `exceptions.py` 体系 | 承载失败原因，供映射层生成业务错误 |
| 主/备模型声明 | 配置（`DeepWorkerSpec` 一部分） | `deepagent/spec.py` | 决定是否有灾备能力 |

## 结构定义
```text
模型调用请求（messages[] + 调用参数）
        │  PRIMARY 调用
        ▼
      失败
        │  判定瞬态/永久
        ▼
FailureContext（错误来源、provider 原始错误、轮次信息）
        │  映射层
        ▼
DeepAgentExecutionError（对外统一业务错误）
```

## 字段说明
| 字段（逻辑名） | 语义 | 约束 |
|---|---|---|
| messages | 本轮消息序列 | 本层只读，不得改写 |
| 调用参数 | 温度、最大 token 等 | 重放时保持一致 |
| 错误来源 | 主模型 / 备用模型 / 非模型阶段 | 需可判定，供映射层选规格 |
| 重发计数 | 本次调用已重发次数 | 仅内存，调用结束即弃 |

## 生命周期
- 请求与失败上下文均为**单次调用级**生命周期，调用结束即释放。
- 不参与跨请求持久化，故本页无持久化 schema。
- 状态序列见 [[repos/infra/submodules/模型灾备切换中间件/state-transition]]。
