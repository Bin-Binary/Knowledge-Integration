---
title: JSON容错修复中间件
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/sanitization_pipeline.py
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
confidence: medium
status: active
---

# 特性耦合：JSON容错修复中间件
> 承载「结构化输出可解析性」这一特性；它与输入清洗管道共享修复算法，与执行器共享失败处置语义。

## 承载特性
| 特性 | 说明 | 承载位置 |
|---|---|---|
| 围栏剥离 | 去掉 ```json ``` 包裹与前后自然语言噪音 | 中间件 / 修复函数 |
| 语法容错 | 引号、尾逗号、括号配平、截断补齐 | 修复函数 |
| 失败可审计 | 修复失败返回显式信号而非伪造对象 | 中间件 hook |

## 耦合关系
```mermaid
graph LR
    Pipe["输入清洗与JSON修复管道"] -->|共享修复步骤| Heal["JSON容错修复中间件"]
    Heal -->|介入解析边界| Runner["运行时执行器"]
    Heal -->|修复失败| Map["异常映射层"]
```

| 耦合对象 | 耦合性质 | 变更影响 |
|---|---|---|
| [[repos/infra/submodules/输入清洗与JSON修复管道/overview]] | 共享算法（松耦合，建议单一实现源） | 修复规则分叉会导致两侧行为不一致 |
| [[repos/infra/submodules/运行时工厂与执行器/overview]] | 被装配、被调用 | 中间件顺序变化会改变「先修 JSON 还是先换模型」的优先级 |
| [[repos/infra/submodules/统一异常与声明式映射/overview]] | 失败上交 | 修复失败的错误码需在映射规格中有对应条目 |

## 变更影响面
- 放宽修复规则：可能把「真错误」修成「看似合法的错数据」，属高风险变更。
- 收紧修复规则：会提高工具调用失败率，需同步检查上层是否有重问机制。
- 与输入清洗管道合并/拆分：影响仓库级清洗能力的唯一实现源，需一次改两处文档。
