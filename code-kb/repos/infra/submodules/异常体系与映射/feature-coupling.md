---
title: 异常体系与映射
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()
  - sources/infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware.awrap_tool_call()
  - sources/infra/deepagent/middlewares/bridge.py:DeepAgentExecutionError()
  - sources/infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
confidence: high
status: active
---

# 特性耦合：异常体系与映射
> 本子模块与「可观测性、输入清洗、恢复策略、第三方 SDK 版本」四类特性存在协议级与隐式耦合，改动异常码或规格顺序会静默改变上游恢复行为。

## 耦合关系图
```mermaid
flowchart LR
    B([本子模块])
    B -- 读取 trace_id --> OBS[可观测性]
    B -- 协议: error_code/metadata --> REC[恢复策略]
    B -- 共享状态: sanitizer 实例 --> SAN[输入清洗管道]
    B -- 直接调用 --> DA[DeepAgent 中间件]
    OAI[openai/httpx/pydantic/langchain] -- 异常类型即映射键 --> B
    B -- 字段名 raw_output 约定 --> OAI
```

## 耦合的特性
- 可观测性（共享状态/全局上下文）：`mapper.__call__` 内部通过 `get_current_trace_id()` 取当前 trace，调用方不显式传 trace_id；一旦上下文未设置，FailureContext.trace_id 会退化为空值而非报错。耦合点在 contextvar 全局状态。
- 恢复策略（协议级耦合）：`category`/`user_friendly_hint`/`metadata` 三个字段被下游用于判定重试与澄清；`error_code` 字符串是双方的隐式契约，无枚举约束。
- 输入清洗管道（共享状态）：`DeepAgentGuardMiddleware.__init__` 在 `sanitizer=None` 时自建 `InputSanitizationPipeline`，与外部注入实例可能并存，行为差异只在清洗规则版本（低置信度）。
- DeepAgent 中间件（直接调用 + 时序）：`abefore_agent` 先清洗再进入模型/工具边界，异常边界在 handler 外层 try 中，顺序颠倒会漏清洗。

## 耦合方式
- 机制：协议级（`error_code` 点分码、`raw_output` 属性名、`metadata` 键名 `user_friendly_hint`/`http_status_code`）、共享状态（trace contextvar、sanitizer 单例）、直接调用（中间件→mapper→FailureContext）。
- 方向：双向。上游 SDK 改异常类名/继承即改映射结果；本模块改规格顺序即改下游恢复分支。
- 隐式项：规格表按注册顺序短路，`DEFAULT_EXCEPTION_SPECS` 注释声明「按匹配优先级排列」，顺序本身是未加锁的契约；`_SENSITIVE_PATTERN` 只覆盖 `sk-*` 与 `Bearer` 两类凭证形态。

## 解耦边界与注意
- 牵连点：新增/删除 `error_code` 会波及恢复策略分支表与前端文案映射；调整 `DEFAULT_EXCEPTION_SPECS` 顺序会改变 `TimeoutError` 与 `APIConnectionError` 等重叠类型的归类结果。
- 同步检查：改 `metadata` 键名须同步 `_build_metadata` 的 `setdefault` 键与 `DeepAgentExecutionError` 读取的 `user_friendly_hint`；改中间件异常边界须复验 `GraphInterrupt`/`Interrupt` 仍放行、`UnicodeError` 仍转 `[TOOL_ERROR]` ToolMessage，否则图中断会被误吞导致死锁（低置信度）。
- 依赖升级：openai/httpx 异常层级调整会使 `exc_types` 元组失配，静默落入 `system.unknown_error`。
