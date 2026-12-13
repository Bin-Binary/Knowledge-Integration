---
title: 模型适配器
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/adapters.py
  - sources/infra/deepagent/spec.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/vector/
confidence: medium
status: active
---

# 特性耦合：模型适配器
> 本单元承载「多 provider 可替换」「模型声明式装配」「chat 与 embedding 双通道」三项特性；
> 任一 provider 参数或凭据规则变化都收敛在此，不对上层产生扩散。

## 承载特性
| 特性 | 说明 | 承载位置 |
|---|---|---|
| 多 provider 可替换 | 上层只认统一接口，换 provider 只改声明 | `adapters.py` |
| 模型声明式装配 | 模型由 `DeepWorkerSpec` 的声明驱动，而非硬编码 | `adapters.py` + `deepagent/spec.py` |
| chat / embedding 双通道 | 同一套适配思路覆盖对话模型与向量化模型 | `adapters.py` + `llm/` |

## 耦合关系
```mermaid
graph LR
    Spec["DeepWorkerSpec<br/>模型声明"] --> Adapt["模型适配器"]
    Adapt --> Chat["chat 模型实例"]
    Adapt --> Embed["embedding 实例"]
    Chat --> Resilient["韧性聊天模型包装"]
    Chat --> Failover["模型灾备切换中间件"]
    Embed --> Vector["向量存储与质量评估"]
```

| 耦合对象 | 耦合性质 | 变更影响 |
|---|---|---|
| [[repos/infra/submodules/韧性聊天模型包装/overview]] | 被依赖（下游包装本单元产物） | 构造入口返回值形态变化会直接影响包装层 |
| [[repos/infra/submodules/模型灾备切换中间件/overview]] | 被依赖（主/备实例来源） | 同上，且需支持「同参数多次构造出等价实例」 |
| [[repos/infra/submodules/向量存储与质量评估/overview]] | 被依赖（embedding 来源） | 维度/归一化约定变化会破坏检索一致性 |
| provider SDK | 外部依赖 | SDK 大版本升级只应影响 `llm/` |

## 变更影响面
- 新增 provider：只增 `llm/` 侧适配 + 声明枚举，不改上层。
- 修改默认超时 / 重试参数：影响 [[repos/infra/submodules/韧性聊天模型包装/overview]] 的实际行为阈值，需同步核对。
- 更换 embedding 模型：必须同步重建向量索引，否则检索语义不一致（低置信度：重建流程待 `vector` 子模块确认）。
