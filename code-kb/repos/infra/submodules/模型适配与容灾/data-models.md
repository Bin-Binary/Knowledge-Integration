---
title: 模型适配与容灾 · 数据结构
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/protocols.py:InputSanitizerProtocol
  - sources/infra/llm/protocols.py:OutputPostProcessorProtocol
  - sources/infra/llm/protocols.py:ModelRecoveryStrategyProtocol
  - sources/infra/llm/strategies/output_healers.py:try_heal_structured_output()
  - sources/infra/exceptions.py:StructuredOutputError
confidence: high
status: active
---

# 数据结构

本子模块**无对象状态机**：全部结构都是单次调用内的瞬时载体（dataclass / Pydantic 模型 / 运行时字典），调用结束即销毁，无持久化与生命周期迁移，故无 `state-transition` 页。

## 1. `ModelRecoveryContext`（`@dataclass`，可变）

| 字段 | 类型 | 默认 | 语义 |
|---|---|---|---|
| `scene` | `str` | 必填 | 调用场景：`chat` / `bind_tools` / `structured_output`，写入日志前缀 `[Resilience:<scene>]` |
| `last_error` | `BaseException` | 必填 | 当前待处理异常，策略失败后由引擎回写 |
| `messages` | `Any` | 必填 | 已清洗入参（`List[BaseMessage]` 或 dict 列表） |
| `kwargs` | `Dict[str, Any]` | 必填 | 浅拷贝调用参数，可安全改写顶层键 |
| `primary_call` | `Callable[[Any, Dict], Awaitable[Any]]` | 必填 | 主模型重发闭包，签名 `(messages, kwargs)` |
| `backup_call` | `Callable \| None` | `None` | 备用模型闭包；`None` 表示未配备用 |
| `attempt` | `int` | `0` | 已失败策略计数，仅用于诊断，引擎不据此做循环控制 |

它是三段式之间的**唯一共享载体**，也是「载荷改写接力」的实现基础。

## 2. 三个插件契约（`@runtime_checkable`）

| Protocol | 方法签名 | 失败语义 |
|---|---|---|
| `InputSanitizerProtocol` | `sanitize(messages) -> Any` | 应幂等；返回同一对象表示未改动 |
| `OutputPostProcessorProtocol` | `wrap_structured_chain(chain, schema, *, include_raw=False) -> Any` | 返回可与 `\|` 拼接的 Runnable；是否抛出由实现决定 |
| `ModelRecoveryStrategyProtocol` | `name` / `can_handle(ctx) -> bool` / `async recover(ctx) -> Any` | `recover` 抛出即交给下一策略 |

## 3. 结构化输出运行时契约

内层 chain 恒以 `include_raw=True` 调用，返回字典：

```python
{"raw": BaseChatModel消息, "parsed": T | None, "parsing_error": Exception | None}
```

- 愈合成功：`include_raw=True` 时返回 `{**res, "parsed": healed, "parsing_error": None}`，否则只返回 `healed`。
- 愈合失败：抛 `StructuredOutputError(message, raw_output, schema_name, metadata)`，`metadata` 仅在 `raw.response_metadata["finish_reason"]` 存在时填充。

`try_heal_structured_output(raw_text, schema) -> Optional[T]` 是纯函数，候选文本依次为：`</think>` 之后内容 → Markdown JSON 围栏捕获组 → 首个 `{` 到最后一个 `}` 的逐级扫描串。

## 4. 静态常量

| 常量 | 位置 | 作用 |
|---|---|---|
| `DEFAULT_MODEL_RECOVERY_ORDER` | `registry.py` | 策略名有序序列，决定管线顺序 |
| `DEFAULT_FAILOVER_EXCEPTIONS` | `strategies/backup_failover.py` | 备用接管默认异常白名单 |
| `_MARKERS` | `strategies/gateway_400_retry.py` | JSON 截断标记元组 |
| `_MARKDOWN_JSON_RE` | `strategies/output_healers.py` | Markdown JSON 围栏正则（`re.IGNORECASE`） |

## 5. 透传的标准 LangChain 结构

`ChatResult` / `ChatGenerationChunk`、`BaseMessage`（清洗后为 `model_copy` 副本）、`RunnableConfig`、`stop`、`run_manager` 按原语义下传，本子模块不新增也不裁剪 LangChain 数据形态——这是「业务零感知」的结构性保证。

契约用法见 [[repos/infra/submodules/模型适配与容灾/api-both]]，不变量见 [[repos/infra/submodules/模型适配与容灾/constrains]]，上级 [[repos/infra/submodules/模型适配与容灾/overview]]，执行链 [[repos/infra/flows/模型调用容灾与降级/主干流程]]。
