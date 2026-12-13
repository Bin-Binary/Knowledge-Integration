---
title: JSON容错修复中间件
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/sanitization_pipeline.py
confidence: low
status: active
---

# 接口：JSON容错修复中间件
> 对外两个面：中间件 hook（自动介入解析边界）+ 可复用的修复函数（供管道与测试直接调用）。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| 中间件构造 | 类构造器，签名待核 | 生成修复中间件实例 | 开关、修复策略选项 | 中间件实例 | — |
| 中间件 hook | LangChain/DeepAgents 中间件协议 | 在结构化输出解析失败时介入修复 | 原始模型输出文本或待解析载荷 | 解析成功的结果，或原样失败信号 | — |
| 文本修复入口 | 函数，签名待核 | 纯函数式修复：文本 → 可解析 JSON 文本 | 原始文本 | 修复后文本 / 失败信号（不改写入参） | — |

> 重入约束：修复入口应为**纯函数**（无副作用、无线程间共享状态），可并发调用；中间件实例不得持有跨请求可变状态。细节见 [[repos/infra/submodules/JSON容错修复中间件/constrains]]。

## 调用方
- 本仓：[[repos/infra/submodules/运行时工厂与执行器/overview]]（装配期挂载中间件）
- 本仓：[[repos/infra/submodules/输入清洗与JSON修复管道/overview]]（复用修复函数）
- 本仓：[[repos/infra/flows/请求执行流/主干流程]]（工具调用与结构化输出解析处）
