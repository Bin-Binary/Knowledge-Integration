---
title: llm容灾适配 核心数据结构
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - llm/protocols.py:ModelRecoveryContext
  - llm/protocols.py:ModelRecoveryStrategyProtocol
  - llm/resilient_model.py:ResilientChatModel
  - llm/resilient_model.py:_ResilientRunnable
  - llm/registry.py:ModelRecoveryRegistry
  - llm/strategies/backup_failover.py:DEFAULT_FAILOVER_EXCEPTIONS
confidence: high
status: active
---

## 管理对象
容灾底座本体：一个「模型外壳 + 策略管线 + 注册表」。管理对象划分依业务域视角（模型调用域），非继承体系（低置信度）。

| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| `ResilientChatModel` | 对外透明的容灾模型外壳 | `primary`/`backup`/`input_sanitizers`/`output_processors`/`recovery_strategies` | `_agenerate`/`_astream`/`bind_tools`/`with_structured_output` |
| `_ResilientRunnable` | 工具与结构化链保护壳 | `_primary`/`_backup`/`_sanitizers`/`_strategies`/`_scene` | `invoke`/`ainvoke` |
| `ModelRecoveryContext` | 策略接力可变上下文 | task 见下 | 原地改写后重发 |
| `ModelRecoveryRegistry` | 策略登记与顺序装配 | 策略名 → 类 | `register()`/`build_pipeline()` |

### ModelRecoveryContext 字段表
| 字段 | 类型 | 语义 | 可变性 |
|---|---|---|---|
| `scene` | `str` | 调用场景 chat/bind_tools/structured_output | 只读 |
| `last_error` | `BaseException` | 最新异常，策略失败后更新 | 可变 |
| `messages` | `Any` | 当前请求消息体，可裁剪改写 | 可变 |
| `kwargs` | `Dict[str, Any]` | 调用参数，如 `max_tokens` 可调小 | 可变 |
| `primary_call` | `Callable[[Any, Dict], Awaitable[Any]]` | 主模型调用闭包 | 只读 |
| `backup_call` | `Optional[...]` | 备模型闭包，`None` 时切备策略不接管 | 只读 |
| `attempt` | `int = 0` | 已接力恢复次数 | 可变 |

### 其他关键类型
| 类型 | 要点 |
|---|---|
| `InputSanitizerProtocol` | `sanitize(messages) -> messages`，无变更须返回原对象 |
| `OutputPostProcessorProtocol` | `wrap_structured_chain(chain, schema, *, include_raw)` |
| `ModelRecoveryStrategyProtocol` | `name` 属性 + `can_handle(ctx)` + `async recover(ctx)` |
| `DEFAULT_FAILOVER_EXCEPTIONS` | 15 类异常元组，含 Pydantic `ValidationError`、`json.JSONDecodeError` |

```text
ResilientChatModel 1─* 协议策略 ; * ─ 1 ModelRecoveryRegistry(build_pipeline) → (策略1..策略N)
_ResilientRunnable 复用 ResileintChatModel 的 sanitizers/strategies ; ModelRecoveryContext 由 _execute_pipeline 创建
```

上游定义见 [[repos/infra/overview]]，装配位置见 [[repos/infra/architecture]]。
