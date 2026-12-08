---
title: llm容灾适配 设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - llm/resilient_model.py:_execute_pipeline()
  - llm/resilient_model.py:ResilientChatModel._astream()
  - llm/registry.py:DEFAULT_MODEL_RECOVERY_ORDER
  - llm/strategies/gateway_400_retry.py:TransientGateway400RetryStrategy.__init__()
  - llm/strategies/backup_failover.py:DEFAULT_FAILOVER_EXCEPTIONS
  - llm/strategies/output_healers.py:try_heal_structured_output()
confidence: high
status: active
---

# infra/llm 容灾底座设计约束

最不可违反的底线：**模型级恢复必须只在本包内完成**，不许上层再叠加重复兜底；策略只能通过协议扩展，不得改动调度核心。

## 1. 业务场景约束
| 约束 | 描述 | 来源 |
|---|---|---|
| 场景标识唯一 | `scene` 仅 `chat`/`bind_tools`/`structured_output` 三类 | code:llm/resilient_model.py:_execute_pipeline() |
| 流式切备窗口 | 仅首 Token 未吐出前允许切备 | code:llm/resilient_model.py:_astream() |

## 2. 功能特性约束
| 约束 | 描述 | 违反后果 | 来源 |
|---|---|---|---|
| 策略顺序固定 | 先 400 原地重发，后异构切备 | 无谓切备、成本翻倍 | code:llm/registry.py:DEFAULT_MODEL_RECOVERY_ORDER |
| 接力语义 | 恢复失败须更新 `ctx.last_error` 并 `attempt+1` | 后续策略误判、异常丢失 | code:llm/resilient_model.py:_execute_pipeline() |
| 注册显式化 | 必须 `@register` + `__init__` 导出 | KeyError 启动失败 | code:llm/strategies/__init__.py |
| 自愈先于切备 | L1 本地清洗 0ms，失败才抛 `StructuredOutputError` | 白白消耗备模配额 | code:llm/strategies/output_healers.py:try_heal_structured_output() |

## 3. 业务规则约束
| 约束 | 描述 | 违反后果 | 来源 |
|---|---|---|---|
| 同步路径不开管线 | `_generate` 直连主模型 | 同步调用无容灾（已知取舍） | code:llm/resilient_model.py:_generate() |
| 异常白名单唯一来源 | `DEFAULT_FAILOVER_EXCEPTIONS` 且**额外追加** `BadRequestError` | 白名单收窄致故障直抛 | code:llm/strategies/backup_failover.py:DEFAULT_FAILOVER_EXCEPTIONS |
| 重发上限 1 次 | `TransientGateway400RetryStrategy(max_retries=1)` | 网关抽风时无限重试放大时延 | code:llm/strategies/gateway_400_retry.py |

## 4. 规格约束
| 名称 | 取值 | 可配性 | 来源 |
|---|---|---|---|
| 策略单文件行数 | ≤70 行 | 编译期约定 | code:llm/strategies/ |
| 400 重试次数 | 1 | 运行时可配 | code:llm/strategies/gateway_400_retry.py |
| 内置策略数 | 2（管线） | 运行时可配 | code:llm/registry.py |

## 5. 安全约束
| 约束 | 描述 | 来源 |
|---|---|---|
| 空字节剥离 | `\x00` 与孤立代理字符必须在发请求前清除 | code:llm/strategies/input_sanitizers.py:_clean_str() |

## 变更检查单
| 触发条件 | 必须检查 |
|---|---|
| 新增恢复策略 | `strategies/__init__` 导出、`ORDER` 位置、`can_handle` 互斥性 |
| 改切备时机 | 首 Token 标记、流式重复输出 |
| 改结构化自愈 | `include_raw` 分支、`StructuredOutputError` 元数据 |

约束影响面见 [[repos/infra/architecture]]，模块定位见 [[repos/infra/overview]]。
