---
title: LLM 容灾适配 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/strategies/output_healers.py
  - sources/infra/sanitization_pipeline.py
confidence: medium
status: active
---

# 特性耦合

结论先行：模型容灾与"结构化输出解析""上下文窗口预算""观测统计"三处强耦合。最容易踩的坑是：容灾重试导致 token 消耗翻倍，但观测只记一次。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 风险 | 验证点 |
|---|---|---|---|
| 结构化输出适配器 | 输出自愈策略被 adapter 触发，解析失败即进入 heal 流程 | 高 | 非法 JSON 能自愈且不丢字段 |
| 上下文裁剪中间件 | 每次 attempt 都重发消息，裁剪后重试成本下降 | 中 | 压缩后重试仍能成功 |
| 观测埋点 | 每次 attempt 都需记录，含最终是否成功 | 中 | attempt 计数与实际请求数一致 |
| 备用模型配置 | 主备模型能力差异（上下文长度、工具调用支持） | 高 | 切备后工具调用与结构化能力仍可用 |
| 异常映射 | 最终失败需落到统一 error_code | 中 | 不可恢复错误错误码正确 |

## 强耦合详解

1. **输入清洗 ⇄ 业务内容**：`input_sanitizers` 为通过网关而做的字符/格式修正，可能与业务需要的原始文本冲突（如代码块中的特殊字符）。修改清洗规则必须回归真实 prompt。
2. **400 重试 ⇄ 网关实现**：策略针对的是特定网关的 400 语义；换网关/换供应商时该策略可能失效甚至有害（对语义错误反复重试）。
3. **备用模型 ⇄ 结构化输出**：备用模型可能不支持原生 structured output，`HybridLangChainAdapter` 需要在提示式结构化与原生之间切换，属最容易出隐性降级的地方。
4. **healer ⇄ 下游解析方**：输出被"修好"后，下游可能已按原始格式写了容错；两层容错叠加会掩盖真实格式问题。

## 反向依赖

- 依赖 [[repos/infra/submodules/可观测性与向量检索/overview]] 提供 attempt 级埋点上下文。
- 依赖 [[repos/infra/submodules/异常体系与声明式映射/overview]] 作为最终失败出口。
- 与 [[repos/infra/submodules/横切中间件链/overview]] 分工：中间件管"要不要发"，容灾管"发失败怎么办"。
