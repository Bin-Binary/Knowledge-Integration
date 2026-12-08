---
title: 异常体系与声明式映射 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py:AgentBusinessError
  - sources/infra/registry_exception_mapper.py
  - sources/infra/default_exception_specs.py
confidence: medium
status: active
---

# 约束

结论先行：三条硬约束决定这个子模块是否可靠——**不泄漏敏感信息**、**不改已发布的 error_code**、**映射自身不可失败**。

## 强约束

1. 映射结果不得包含绝对路径、凭据、堆栈、内部对象 repr。路径必须先虚拟化。
2. 已发布 error_code 只增不改；语义变化用新码。
3. 映射不可抛异常；任何内部失败回退兜底规格。
4. 业务异常必须继承 `AgentBusinessError` 族，禁止裸 `Exception` 携带业务含义。
5. 映射是纯计算：不 I/O、不读环境变量、不依赖时钟（便于回放与单测）。

## 资源约束

| 约束 | 说明 |
|---|---|
| 规则数量 | 规则表线性求值，规则过多会拖慢异常高频路径；建议按类型分组后仅在同组内匹配 |
| 消息长度 | 面向模型的错误文本需控制在几十字量级，过长会挤占上下文 |
| 日志体量 | 同一错误在多层重复映射会产生重复日志，应在边界处只映射一次 |

## 能力边界

- 不做自动重试与熔断（由 [[repos/infra/submodules/LLM容灾适配/overview]] 与上层负责）。
- 不做多语言/文案本地化，消息为开发与模型可读的技术文本。
- 不做错误聚合统计，聚合在观测侧。
- 无法对未捕获的进程级崩溃（OOM、段错误）做映射。

## 约定（团队级）

- 新错误场景的完整流程：定义错误码 → 补默认规格 → 在抛错点抛业务异常 → 回归映射结果 → 更新 [[repos/infra/api-surface]]。
- 工具内部的"可预期失败"必须返回结构化文本，不得抛异常穿过工具边界。

## 相关页面

- 规格字段：[[repos/infra/submodules/异常体系与声明式映射/data-models]]
- 跨仓错误码契约：[[global/contracts/工具调用协议]]
