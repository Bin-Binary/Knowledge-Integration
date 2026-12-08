---
title: LLM 容灾适配 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/strategies/backup_failover.py
  - sources/infra/llm/strategies/output_healers.py
confidence: medium
status: active
---

# 约束

结论先行：容灾是"用成本换成功率"的机制，因此约束围绕**重试预算**与**语义保真**两点：不能无限重试，也不能修出模型没说过的内容。

## 强约束

1. 每次调用的 attempt 有上限；达到上限必须 `FAILED`，禁止无限重试。
2. 不可恢复错误（鉴权失败、请求参数非法、配额耗尽）不得进重试/切换，直接失败。
3. 输出自愈只能修**结构**（JSON 语法、缺失闭合符、前后缀噪声），不得添加业务字段或改写数值。
4. 输入清洗不得删除业务关键字符；改动清洗规则必须用真实 prompt 回归。
5. 任何策略必须同时实现同步与异步路径，不允许只覆盖其中一条。

## 成本与资源约束

| 约束 | 说明 |
|---|---|
| token 成本 | 每次 attempt 都是一次完整调用；重试等价于成倍 token 消耗，长 prompt 场景尤需谨慎 |
| 备用模型额度 | 备用模型通常额度更紧，切换策略应保守 |
| 时延 | 重试串行叠加时延；对时延敏感场景应缩短单次超时 |
| 日志体量 | attempt 级埋点会放大日志量，需采样 |

## 能力边界

- 不做跨请求的熔断/降级开关（无全局状态），连续失败不会自动"停手"，需上层加熔断。
- 不做多模型并行竞速（不实现 hedged requests）。
- 不做 prompt 长度自适应截断，截断策略在中间件侧。
- 不能保证切备用后能力等价：工具调用、结构化输出、上下文窗口可能降级。

## 兼容性约束

- 依赖 LangChain `BaseChatModel` 协议；升级 LangChain 大版本需回归同步/异步/流式/批处理四条路径。
- 依赖供应商错误码语义；更换网关必须重新校准 `gateway_400_retry` 的匹配条件。

## 相关页面

- 失败出口：[[repos/infra/submodules/异常体系与声明式映射/overview]]
- 策略执行顺序：[[repos/infra/submodules/LLM容灾适配/state-transition]]
