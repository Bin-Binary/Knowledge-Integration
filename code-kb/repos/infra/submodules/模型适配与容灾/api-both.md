---
title: 模型适配与容灾 · 双视角 API
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/resilient_model.py:_ResilientRunnable.ainvoke()
  - sources/infra/llm/adapters.py:LangChainStructuredAdapter.generate_structured()
  - sources/infra/llm/adapters.py:HybridLangChainAdapter.astream_text()
  - sources/infra/llm/registry.py:ModelRecoveryRegistry.register()
  - sources/infra/llm/protocols.py:ModelRecoveryStrategyProtocol
confidence: high
status: active
---

# 双视角 API

## A. 业务消费者视角

### A1. `ResilientChatModel`

Pydantic 模型（继承 `BaseChatModel`），可注入字段：

| 字段 | 默认值 | 说明 |
|---|---|---|
| `primary` | 必填 | 主 `BaseChatModel` |
| `backup` | `None` | 备用模型；为 `None` 时全部降级能力关闭 |
| `input_sanitizers` | `(Utf8ControlCharSanitizer(),)` | Stage 1 插件元组 |
| `output_processors` | `(L1StructuredJsonHealer(),)` | Stage 2 插件元组 |
| `recovery_strategies` | `ModelRecoveryRegistry.build_pipeline` | Stage 3 策略管线工厂 |

三组标准入口：

1. `await model.ainvoke(msgs)` / `_agenerate(...)`：异步主路径，走完整三段式。
2. `model.bind_tools(tools)` → `_ResilientRunnable(scene="bind_tools")`；`model.with_structured_output(schema)` → `_ResilientRunnable(scene="structured_output")`，`ainvoke` 均进入同一恢复管线。
3. `async for chunk in model.astream(msgs)`：流式，首 Token 前可切备。

> `with_structured_output` 会**强制**向内层注入 `include_raw=True`——自愈器必须拿到 `raw` 原文与 `parsing_error` 才能判定是否愈合。

### A2. 协议适配器

- `LangChainStructuredAdapter.generate_structured(messages, response_schema, **kwargs)`：`@log_execution("LLM.generate_structured")`；`method=None` 时不下传 `method` 关键字。
- `HybridLangChainAdapter.astream_text(...)`：逐 chunk 取 `content`，空内容跳过，产出 `str` 流。
- `HybridLangChainAdapter.generate_with_tools(messages, tools, **kwargs)`：`tools` 为空走裸模型，非空才 `bind_tools(list(tools))`。
- `sources/infra/adapters.py` 仅为兼容门面，新代码应从 `infra.llm` 导入。

## B. 扩展者视角

### B1. 三个契约（`@runtime_checkable`，鸭子类型）

```python
class InputSanitizerProtocol(Protocol):          # Stage 1
    def sanitize(self, messages: Any) -> Any: ...

class OutputPostProcessorProtocol(Protocol):     # Stage 2
    def wrap_structured_chain(self, chain: Any, schema: Any, *, include_raw: bool = False) -> Any: ...

class ModelRecoveryStrategyProtocol(Protocol):   # Stage 3
    @property
    def name(self) -> str: ...
    def can_handle(self, ctx: ModelRecoveryContext) -> bool: ...
    async def recover(self, ctx: ModelRecoveryContext) -> Any: ...
```

### B2. 注册与装配

```python
@ModelRecoveryRegistry.register("transient_gateway_400_retry")
class MyStrategy: ...
```

装配两条路径：默认 `build_pipeline()`（按 `DEFAULT_MODEL_RECOVERY_ORDER`）；或显式传元组覆盖 `recovery_strategies`，按场景只保留部分策略。

### B3. 上下文可写，接力式恢复

`ModelRecoveryContext` 是**可变**对象：策略在 `recover()` 内可改写 `ctx.messages` / `ctx.kwargs` 后再次 `ctx.primary_call(...)`；若抛出新异常，引擎写回 `ctx.last_error` 并 `attempt += 1` 交给下一条策略。

约束见 [[repos/infra/submodules/模型适配与容灾/constrains]]，字段定义见 [[repos/infra/submodules/模型适配与容灾/data-models]]，上级 [[repos/infra/submodules/模型适配与容灾/overview]]。
