---
title: LLM 容灾适配 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/strategies/backup_failover.py
  - sources/infra/llm/strategies/gateway_400_retry.py
confidence: high
status: active
---

# 状态迁移规则

结论先行：一次模型调用的生命周期就是一部**恢复状态机**：从主调用出发，遇错由策略决定"就地修 / 重发 / 换模型 / 放弃"。状态全部收敛在 `ModelRecoveryContext` 里，故可完整回放。

## 状态定义

| 状态 | 语义 | 对应动作 |
|---|---|---|
| `PREPARING` | 组装消息与参数，可能先做输入清洗 | 输入侧 sanitizer |
| `PRIMARY_CALL` | 调主模型 | `primary_call` |
| `ERROR_DETECTED` | 捕获到错误，进入策略判定 | 异常归类（可恢复/不可恢复） |
| `RETRYING` | 就地重试（如网关 400 修正后重发） | `gateway_400_retry` 等 |
| `FAILING_OVER` | 切换到备用模型重新发起 | `backup_failover` |
| `HEALING` | 输出非法（如 JSON 破损）时就地修复 | `output_healers` |
| `COMPLETED`（终态） | 拿到可用结果 | 返回上层 |
| `FAILED`（终态） | 策略耗尽或不可恢复 | 抛异常/映射错误码 |

## 迁移图

```mermaid
stateDiagram-v2
    [*] --> PREPARING
    PREPARING --> PRIMARY_CALL
    PRIMARY_CALL --> COMPLETED: 成功且输出合法
    PRIMARY_CALL --> ERROR_DETECTED: 抛错
    PRIMARY_CALL --> HEALING: 成功但输出不可解析
    ERROR_DETECTED --> RETRYING: 可恢复且策略匹配
    ERROR_DETECTED --> FAILING_OVER: 主模型不可用
    ERROR_DETECTED --> FAILED: 不可恢复/attempt 耗尽
    RETRYING --> PRIMARY_CALL: attempt+1
    FAILING_OVER --> PRIMARY_CALL: 目标切换为备用
    HEALING --> COMPLETED: 修复成功
    HEALING --> FAILED: 修复失败
```

## 迁移规则

| 规则 | 说明 |
|---|---|
| 顺序优先 | 策略按注册顺序求值，先匹配先执行；一次错误通常只被一个策略消化 |
| attempt 单调递增 | 每次重试/切换都消耗一次 attempt，包装层用上限终止死循环 |
| 不可恢复快速失败 | 鉴权、参数非法、配额耗尽直接 `FAILED`，不浪费备用模型额度 |
| 修复不改语义 | `HEALING` 只补结构（引号、括号、截断补全），不得臆造业务字段 |
| 切换单向 | 切到备用后不再自动切回主模型（同一次调用内），避免抖动 |

## 边界情况

- 流式场景：已在流式输出中途失败时，重试必然产生"重复前缀"，需上层去重或降级非流式。
- 备用也失败：`FAILED` 终态，错误信息保留最后一次错误（`last_error`），而非首次。
- 观测：每次迁移都应有记录，否则线上只能看到"最终成功"，无法评估容灾有效性。详见 LLM 容灾自愈流程（待深挖）。
