---
title: 输入清洗与JSON修复管道
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/sanitization_pipeline.py
  - sources/infra/__init__.py
confidence: low
status: active
---

# 接口：输入清洗与JSON修复管道
> 对外提供「一次性清洗」与「按步骤组合」两种用法，函数级签名待 deep-dive 补齐。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| 管道执行入口 | 函数/类方法，签名待核 | 对给定载荷顺序执行全部步骤 | 原始载荷（消息文本 / 结构化输出文本） | 清洗结果 + 执行记录（或失败信号） | — |
| 单步清洗步骤 | 纯函数集合，签名待核 | 提供可单独调用的清洗/修复步骤 | 文本 | 处理后文本 | — |
| 包门面再导出 | `infra.__init__` 公共符号 | 允许上层直接导入清洗能力 | 同上 | 同上 | — |

> 重入约束：所有步骤须为纯函数或示例级无副作用对象；管道执行本身不持有跨调用状态，可并发调用。

## 调用方
- 本仓：[[repos/infra/submodules/运行时工厂与执行器/overview]]（执行前清洗）
- 本仓：[[repos/infra/submodules/JSON容错修复中间件/overview]]（复用修复步骤）
- 本仓：[[repos/infra/flows/请求执行流/主干流程]]
