---
title: llm容灾适配 对外提供接口与依赖消费接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - llm/resilient_model.py:ResilientChatModel._agenerate()
  - llm/resilient_model.py:ResilientChatModel._astream()
  - llm/resilient_model.py:ResilientChatModel.bind_tools()
  - llm/resilient_model.py:ResilientChatModel.with_structured_output()
  - llm/adapters.py:LangChainStructuredAdapter.generate_structured()
  - llm/adapters.py:HybridLangChainAdapter.astream_text()
  - llm/adapters.py:HybridLangChainAdapter.generate_with_tools()
  - llm/registry.py:ModelRecoveryRegistry.register()
confidence: high
status: active
---

## 对外提供接口

| 接口 | 签名要点 | 约束 |
|---|---|---|
| `ResilientChatModel._agenerate()` | `(messages, stop, run_manager, **kw) -> ChatResult` | 走 `_execute_pipeline`，同/异步路径不一致：`_generate` 直连主模型不开管线 |
| `ResilientChatModel._astream()` | `-> AsyncIterator[ChatGenerationChunk]` | 仅在**首 Token 前**失败切备；已 yield 则原样抛出 |
| `bind_tools()` | `(tools, **kw) -> Runnable` | 返回 `_ResilientRunnable`，scene="bind_tools" |
| `with_structured_output()` | `(schema, **kw) -> Runnable` | 强制 `include_raw=True`，挂载 output_processors，scene="structured_output" |
| `LangChainStructuredAdapter.generate_structured()` | `(messages, response_schema) -> T` | json_mode 下自动补 JSON 关键词提示 |
| `HybridLangChainAdapter.astream_text()` | `-> AsyncIterator[str]` | 仅吐出非空 `chunk.content` |
| `HybridLangChainAdapter.generate_with_tools()` | `(messages, tools) -> Any` | tools 为空时退化为纯文本调用 |
| `ModelRecoveryRegistry.register()` / `build_pipeline()` | `name` → 类；`order` → 策略元组 | 未注册名称抛 KeyError |

## 依赖消费接口

| 消费对象 | 用途 |
|---|---|
| `BaseChatModel._generate/_agenerate/_astream/bind_tools/with_structured_output` | 主备模型真实调用通道 |
| `ModelRecoveryContext`（protocols） | 策略间载荷接力契约 |
| `infra.exceptions.StructuredOutputError / ModelServiceUnavailableError` | 触发阶段 3 的信号 |
| `infra.observability.log_execution` | 结构化生成/工具调用埋点 |
| `StructuredLLMProtocol / StreamingLLMProtocol / ToolCallingLLMProtocol`（protocols 包） | 适配器实现目标 |

架构位置见 [[repos/infra/architecture]]，仓库总览见 [[repos/infra/overview]]。
