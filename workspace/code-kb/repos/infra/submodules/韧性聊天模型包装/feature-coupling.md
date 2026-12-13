---
title: 韧性聊天模型包装
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/middlewares/
confidence: medium
status: active
---

# 特性耦合：韧性聊天模型包装
> 承载「调用级韧性」「伪终止续推」「接口透传」三项特性；与灾备中间件形成「单次调用 / 流程编排」两层容灾。

## 承载特性
| 特性 | 说明 | 承载位置 |
|---|---|---|
| 调用级韧性 | 有限重试 + 异常归类 | `deepagent/spec.py` |
| 伪终止续推 | 检测不完整输出并追加调用补全 | 同上 |
| 接口透传 | 对外与原生 chat 模型契约一致 | 同上 |

## 耦合关系
```mermaid
graph LR
    Adapt["模型适配器"] -->|底层实例| Resilient["韧性聊天模型包装"]
    Resilient -->|作为内层模型| Failover["模型灾备切换中间件"]
    Resilient -->|被装配| Factory["运行时工厂"]
    Spec["DeepWorkerSpec"] -->|持有/声明| Resilient
```

| 耦合对象 | 耦合性质 | 变更影响 |
|---|---|---|
| [[repos/infra/submodules/模型适配器/overview]] | 依赖 | 底层实例协议变化直接破坏包装契约 |
| [[repos/infra/submodules/模型灾备切换中间件/overview]] | 职责相邻、可能叠加 | 重试若两层都做会放大调用量，需明确唯一责任方（低置信度） |
| [[repos/infra/submodules/运行时配置规范/overview]] | 被持有 | `DeepWorkerSpec` 字段变更需同步此处策略参数 |

## 变更影响面
- 改变伪终止判据：直接影响输出完整性与 token 成本（风险点）。
- 改变重试上限：影响单轮时延上限。
- 改为不支持流式：会破坏上层流式展示能力。
