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
  - sources/infra/registry_exception_mapper.py
confidence: medium
status: active
---

# 特性耦合：模型灾备切换中间件
> 承载「瞬态错误自愈」「主备模型切换」「异常上交标准化」三项特性；
> 它与韧性包装、异常映射层三方共同决定「一次失败最终以什么形态到达业务方」。

## 承载特性
| 特性 | 说明 | 承载位置 |
|---|---|---|
| 瞬态错误自愈 | 瞬态 400 类错误原地重发，避免跨模型切换带来的成本 | `deepagent/middlewares/` 中间件 |
| 主备灾备切换 | 主模型持续失败时切备用模型重放请求 | 同上 + `DeepWorkerSpec` 中的备用模型声明 |
| 异常上交 | 最终失败不做吞没，交由异常映射层标准化 | `exceptions.py` / `registry_exception_mapper.py` |

## 耦合关系
```mermaid
graph LR
    Spec["DeepWorkerSpec<br/>主/备模型声明"] --> MW["模型灾备切换中间件"]
    Adapt["模型适配器"] -->|实例| MW
    MW -->|失败上交| Map["RegistryExceptionMapper"]
    Map -->|FailureContext| Err["DeepAgentExecutionError"]
    MW -->|中断透传| GI["GraphInterrupt"]
```

| 耦合对象 | 耦合性质 | 变更影响 |
|---|---|---|
| [[repos/infra/submodules/模型适配器/overview]] | 依赖 | 构造失败/实例形态变化会直接影响切换可用性 |
| [[repos/infra/submodules/韧性聊天模型包装/overview]] | 协作（职责相邻，边界待核） | 两层若都做重试会放大请求量，需明确唯一重试责任方 |
| [[repos/infra/submodules/统一异常与声明式映射/overview]] | 依赖 | 抛出的异常类型必须能被映射层识别，否则降级为通用错误 |
| `GraphInterrupt` 语义 | 外部契约 | 中断必须透传；被本层误判为瞬态错误会导致中断丢失 |

## 变更影响面
- 调整重发次数上限：直接影响时延上限与 provider 侧调用量。
- 新增/移除备用模型：影响灾备命中率，需同步 `DeepWorkerSpec` 声明与文档。
- 改变错误判定口径：可能把永久错误误判为瞬态，造成无谓重试放大（风险点）。
