---
title: 输入清洗与JSON修复管道
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/sanitization_pipeline.py
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/deepagent/middlewares/
confidence: medium
status: active
---

# 特性耦合：输入清洗与JSON修复管道
> 承载「输入规整」「解析韧性」「单一实现源」三项特性；它是横切件，因此耦合面宽但耦合强度低。

## 承载特性
| 特性 | 说明 | 承载位置 |
|---|---|---|
| 输入规整 | 剔除不可控字符与噪音，稳定下游解析 | 清洗步骤集 |
| 解析韧性 | 语法层 JSON 修复 | 修复步骤（与中间件共享） |
| 单一实现源 | 全仓清洗规则只此一处定义 | 管道整体 |

## 耦合关系
```mermaid
graph LR
    Runner["运行时执行器"] -->|调用| Pipe["输入清洗与JSON修复管道"]
    Heal["JSON容错修复中间件"] -->|复用步骤| Pipe
    Pipe -->|规整后载荷| Runner
    Pipe -.->|规则变更通知| Doc["api-depend / constrains 文档"]
```

| 耦合对象 | 耦合性质 | 变更影响 |
|---|---|---|
| [[repos/infra/submodules/运行时工厂与执行器/overview]] | 被调用（主要消费者） | 接口形态变化影响执行主链路 |
| [[repos/infra/submodules/JSON容错修复中间件/overview]] | 被复用 | 规则分叉会导致同输入两种结果 |
| [[repos/infra/submodules/受控文件系统后端/overview]] | 相邻但不同源 | 编码问题由后端回退处理，本管道不接管编码降级 |

## 变更影响面
- 新增清洗步骤：所有消费方行为同时改变，需回归执行主链路。
- 删除「宽松修复」能力：会提高结构化输出失败率，需评估重问成本。
- 引入第三方清洗依赖：会破坏「纯标准库」这一零强依赖特性（当前证据显示无第三方强依赖）。
