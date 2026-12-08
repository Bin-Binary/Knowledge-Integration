---
title: 异常体系与声明式映射 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/registry_exception_mapper.py
  - sources/infra/default_exception_specs.py
  - sources/infra/exceptions.py:AgentBusinessError
confidence: medium
status: active
---

# 状态迁移规则

结论先行：映射过程本身是一条**判定流水线**：从原始异常出发，逐条规则求值，命中即定型；未命中则落入兜底规格。状态少但顺序极其关键。

## 状态定义

| 状态 | 语义 |
|---|---|
| `RAW_EXCEPTION` | 捕获到任意异常对象 |
| `NORMALIZED` | 已提取类型、消息、上下文字段（去堆栈、去对象引用） |
| `CANDIDATES` | 已筛出可匹配的规则集合 |
| `MATCHED` | 命中某条具体规则 |
| `FALLBACK` | 未命中任何规则，落到兜底规格 |
| `SPEC_READY`（终态） | 规格可被消费（文本化 / 上报 / 告警） |

## 迁移图

```mermaid
stateDiagram-v2
    [*] --> RAW_EXCEPTION
    RAW_EXCEPTION --> NORMALIZED: 提取类型与消息
    NORMALIZED --> CANDIDATES: 按类型分组
    CANDIDATES --> MATCHED: 最具体规则命中
    CANDIDATES --> FALLBACK: 无规则命中
    MATCHED --> SPEC_READY
    FALLBACK --> SPEC_READY
```

## 匹配优先级（决定性规则）

| 优先级 | 规则类别 | 示例 |
|---|---|---|
| 1（最高） | 已注册的业务异常子类 | `AgentBusinessError` 的直接子类 |
| 2 | 精确类型 + 上下文 | 文件守卫拒绝 + 操作类型 |
| 3 | 精确类型 | 特定第三方异常类型 |
| 4 | 类型族 + 消息特征 | 网络类异常 + "timeout" |
| 5（兜底） | 未知 | 统一 `unknown` 规格 |

原则：**特异性递减**。同一层级内，后注册覆盖先注册，便于上层局部改写默认行为。

## 迁移规则

- 一旦进入 `SPEC_READY` 即不可再改（映射结果冻结），避免处理路径中途变化。
- `FALLBACK` 不是错误：它是设计内的降级路径，必须保证消息可读且不含敏感信息。
- 映射**无副作用、幂等**：同一异常重复映射结果一致，可安全用于重试路径。
- 映射失败（如自定义规则抛错）必须回退到兜底规格，不得抛二次异常。

## 与其他状态机的接缝

- 从 [[repos/infra/submodules/LLM容灾适配/state-transition]] 的 `FAILED` 终态接入本流水线，得到最终 error_code。
- 从 [[repos/infra/submodules/横切中间件链/state-transition]] 的 `DENIED` 分支接入，得到给模型看的拒绝文本。
