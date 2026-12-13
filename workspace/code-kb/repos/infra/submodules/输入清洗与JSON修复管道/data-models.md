---
title: 输入清洗与JSON修复管道
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/sanitization_pipeline.py
confidence: low
status: active
---

# 数据模型：输入清洗与JSON修复管道
> 本单元无持久化 schema；数据模型是「载荷 + 步骤 + 步骤结果」三件内存对象。

## 数据模型清单
| 模型 | 性质 | 定义位置 | 用途 |
|---|---|---|---|
| 载荷 payload | 内存对象（文本或结构化文本） | 调用方传入 | 待清洗内容 |
| 清洗步骤 step | 可调用对象（纯函数） | `sanitization_pipeline.py` | 单条清洗/修复规则 |
| 步骤结果 | 内存对象（处理后文本 + 状态） | 管道产出 | 供上层判断是否可用 |

## 结构定义
```text
Pipeline = [step_1, step_2, ..., step_n]（有序）
run(payload):
    cur = payload
    for step in Pipeline:
        cur = step(cur)
    return cur
```

## 字段说明
| 字段（逻辑名） | 语义 | 约束 |
|---|---|---|
| 步骤顺序 | 决定语义先后 | 显式声明，不改运行时重排 |
| 步骤名 | 用于日志与失败定位 | 稳定、可检索 |

## 生命周期
- 全部为调用内临时对象，不跨请求保存。
- 无对象状态机，不设 `state-transition.md`。
