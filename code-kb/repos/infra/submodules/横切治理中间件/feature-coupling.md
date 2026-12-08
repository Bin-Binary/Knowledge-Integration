---
title: 横切治理中间件
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/middlewares/registry.py:DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
  - infra/deepagent/middlewares/__init__.py:_build_context_window()
  - infra/deepagent/middlewares/__init__.py:_build_tool_sanitizer()
  - infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware.awrap_tool_call()
  - infra/deepagent/middlewares/telemetry.py:DeepAgentTelemetryMiddleware.awrap_tool_call()
confidence: medium
status: active
---

# 特性耦合：横切治理中间件
> 四个中间件在顺序、计数、放行规则与工具入参上互相咬合：顺序错、放行漏、路径错都会被静默吞掉而非报错。

## 耦合关系图
```mermaid
flowchart LR
    G[guard] -- 顺序/异常边界包裹 --> T[telemetry]
    T -- 顺序/现场状态 --> C[context_window]
    C -- 顺序/改写 messages --> S[tool_sanitizer]
    G -- GraphInterrupt 放行约定 --> T
    T -- 同类放行约定 --> C
    S -- 归一后的 path --> FS[(工具真实实现)]
    SPEC[DeepWorkerSpec] -- 特性开关 --> C
    SPEC -- 特性开关 --> S
    CTX[MiddlewareBuildContext] -- 共享只读上下文 --> G
```

## 耦合的特性
- **顺序耦合（洋葱次序）**：`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 是字符串元组，`build_pipeline` 按序实例化后交由 LangGraph 反向包裹；`guard` 位于最外层，因此它能捕获内层 `context_window`/`tool_sanitizer` 抛出的异常，而 `tool_sanitizer` 的入参修复发生在最贴近工具处。任何改序都会改变「异常先被谁看到」与「入参先被谁改」。
- **放行约定耦合**：`guard`、`telemetry` 均按 `type(exc).__name__ in ("GraphInterrupt","Interrupt")` 的**字符串名**判定放行，不 import 异常类。属隐式协议级耦合：上游改名或换包，中断会被误当普通异常吞成业务错误。
- **共享构建上下文**：四个 builder 共同消费同一个 frozen `MiddlewareBuildContext`（`scoped_name`/`spec`/`effective_ws`/`sanitizer`/`exception_mapper`/`max_rounds`），任一字段语义变化四处同时受影响。
- **特性开关耦合**：`context_window` 由 `spec.enable_in_task_compaction` 控制，`tool_sanitizer` 由 `ctx.effective_ws` 是否为空控制；二者返回 `None` 后该环节缺席，但其余中间件行为不变（链变短而非报错）。
- **消息改写链耦合**：`context_window` 通过 `request.override(messages=...)` 改写，`guard` 在 `abefore_agent` 也返回新 `messages` 列表；两者都依赖 `ToolMessage.tool_call_id` 配对不被破坏。
- **日志/埋点字段耦合**：`telemetry` 的入参摘要对 `file_path`/`path`/`command`/`pattern` 等键名硬编码优先抽取（低置信度：键名集合与工具 schema 是否同步无代码约束）。

## 耦合方式
- 机制：**直接调用**——`__init__.py` 的 builder 直接 new 各中间件类；`guard` 直接调用 `InputSanitizationPipeline.asanitize` 与 `map_deepagent_exception`。
- 机制：**共享状态**——`telemetry._round_counter` 为实例计数，在 `abefore_agent` 重置；`context_window` 刻意改为「直接从 messages 数 AIMessage 条数」而非实例计数，以规避并发 Subagent 串扰。
- 机制：**协议级耦合**——异常类名字符串、`tool_call` 字典的 `name`/`args`/`id` 字段布局。
- 方向：单向为主（顺序 → 内层），异常反向流出（内层 → 外层 `guard`）。

## 解耦边界与注意
- 改 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` → 必须同步检查异常捕获层级、工具入参归一与工具执行的先后、埋点耗时是否包含压缩开销。
- 改 LangGraph 中断异常类名 → 必须同步核对 `guard`、`telemetry` 两处字符串放行名单，漏改会把中断误转为失败上下文。
- 改 `MiddlewareBuildContext` 字段 → 必须同步四个 builder 与所有上游构造点；`frozen=True` 意味着只能整体重建。
- 关闭 `enable_in_task_compaction` 或 `effective_ws` 为空 → 链变短，须确认没有下游代码按索引或长度假设中间件数量（低置信度：当前源码未发现按索引取值）。
- 改 `ToolMessage` 折叠逻辑 → 必须保证 `tool_call_id` 与 `name` 原样带出，否则消息序列校验失败。
- 改工具 schema 的关键参数名 → 必须同步 `telemetry` 优先键与 `tool_sanitizer` 的 `path`/`file_path` 列表，否则修复与摘要静默失效。
