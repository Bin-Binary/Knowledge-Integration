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

# 数据模型：JSON容错修复中间件
> 本单元**不定义持久化 schema**；其数据模型是「原始文本 → 修复后文本 → 解析对象」的转换契约。

## 数据模型清单
| 模型 | 性质 | 定义位置 | 用途 |
|---|---|---|---|
| 原始模型输出文本 | 内存字符串 | provider 响应 | 修复输入 |
| 修复后 JSON 文本 | 内存字符串 | 本单元产出 | 供 `json.loads` 解析 |
| 修复失败信号 | 异常/哨兵 | 本单元产出 | 显式表达不可修复 |
| 解析对象 | Python `dict`/`list` | 标准库解析 | 上层消费 |

## 结构定义
```text
原始文本（含 ```json 围栏 / 尾逗号 / 单引号 / 截断）
        │  strip_noise()
        │  fix_syntax()
        ▼
修复后文本 ──json.loads──▶ dict | list
        │
        └─ 失败 ──▶ 失败信号（异常/哨兵）
```

## 字段说明
| 字段（逻辑名） | 语义 | 约束 |
|---|---|---|
| 修复动作列表 | 本次实际执行的修复步骤（可选，便于审计） | 不得包含语义改写 |
| 是否可解析 | 修复后的可解析性判定 | 必须显式返回，不靠副作用 |

## 生命周期
- 全部为单次调用内的临时对象，调用结束即弃。
- 无跨请求状态、无持久化，故**无对象状态机**，不设 `state-transition.md`。
