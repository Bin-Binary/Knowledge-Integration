---
title: llm容灾适配 耦合点与变更影响
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - llm/resilient_model.py:_execute_pipeline()
  - llm/registry.py:ModelRecoveryRegistry.build_pipeline()
  - llm/strategies/__init__.py:BackupModelFailoverStrategy
  - llm/strategies/backup_failover.py:BackupModelFailoverStrategy.can_handle()
  - llm/strategies/gateway_400_retry.py:TransientGateway400RetryStrategy.can_handle()
  - llm/strategies/output_healers.py:L1StructuredJsonHealer.wrap_structured_chain()
  - llm/strategies/input_sanitizers.py:Utf8ControlCharSanitizer.sanitize()
confidence: high
status: active
---

## 耦合点

| 耦合点 | 耦合方式 | 风险 |
|---|---|---|
| `strategies/__init__.py` ↔ `registry` | import 副作用触发 `@register` | 未导出即静默不注册，`build_pipeline` 抛 KeyError |
| `registry.DEFAULT_MODEL_RECOVERY_ORDER` ↔ 策略 name 字符串 | 弱字符串契约 | 改名/漏注册导致启动期失败 |
| `_execute_pipeline` ↔ `ModelRecoveryContext` 字段 | 共享可变上下文 | 策略私自改写 `messages/kwargs` 会顺延影响后续策略 |
| `L1StructuredJsonHealer` ↔ `StructuredOutputError` | 异常作为阶段 2→3 的唯一通道 | 忘抛异常则容灾链永不触发 |
| `ResilientChatModel` ↔ `_ResilientRunnable` | 重复持有 sanitizers/strategies | 两处逻辑需同步，否则工具链与对话链行为漂移 |
| `adapters` ↔ `protocols` 包 + `infra.observability` | 反向依赖 | 适配器签名变更波及全部上层调用 |

## 变更影响

| 变更 | 影响 |
|---|---|
| 新增策略 | 改 3 处：策略文件、`strategies/__init__` 导出、`ORDER` 排序 |
| 改 `_astream` 切备时机 | 已 yield 判定是幂等/重复输出防线，改动易致流式重复 |
| 改 `with_structured_output` 的 `include_raw` | `_heal_or_raise` 返回结构随之变化，上层解包崩 |
| 改清理函数 `_clean_str` | 直接影响网关 400 触发率，需回归 input_sanitizers 单测 |
| 改 `DEFAULT_FAILOVER_EXCEPTIONS` | 异常白名单收窄即导致可恢复故障直抛上游 |

全景见 [[repos/infra/overview]]，落地层级见 [[repos/infra/architecture]]。
