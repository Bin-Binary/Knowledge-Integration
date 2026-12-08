---
title: 模型适配与容灾 · 约束与不变量
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:_execute_pipeline()
  - sources/infra/llm/resilient_model.py:_ResilientRunnable.invoke()
  - sources/infra/llm/strategies/backup_failover.py:DEFAULT_FAILOVER_EXCEPTIONS
  - sources/infra/llm/strategies/gateway_400_retry.py:TransientGateway400RetryStrategy.recover()
  - sources/infra/llm/adapters.py:LangChainStructuredAdapter._ensure_json_keyword()
  - sources/infra/llm/registry.py:ModelRecoveryRegistry.build_pipeline()
confidence: medium
status: active
---

# 约束与不变量

## 1. 恢复引擎不变量

- **异常必须恰好逃逸一次**：若某策略改写失败（`ctx.last_error is not initial_err`），抛 `ctx.last_error from initial_err` 保留因果链；否则重抛 `initial_err`。策略不得吞异常后返回 `None`——返回值即视为成功。
- **`can_handle` 为假必须零副作用**：不得在其中修改 `ctx`。
- **管线只前进一次**：单次顺序遍历，不循环回退、不重排；第 N 条抛错后只能由第 N+1 条接手。
- **`ctx.kwargs` 是浅拷贝**：改写顶层键不污染调用方；嵌套可变值仍共享引用，须走 `model_copy` 或新建对象。

## 2. 同步路径能力缺失（硬约束）

`_generate()`、`_ResilientRunnable.invoke()` 仅执行 `_clean_messages()` / `_clean()` 后直连主模型，不捕获异常、不触发策略。依赖容灾的逻辑**必须**走 async（`ainvoke`/`astream`/`_agenerate`）；给同步调用配备 `backup` 是无效配置。

## 3. 流式约束

- 仅 `has_yielded == False` 且 `backup is not None` 时切换；已产出 token 后异常必然上抛。
- 切换后不重放失败前缀，直接用同一 `safe_msgs` 请求备用模型，业务需容忍重复/缺失边界。
- 流式路径不经 `recovery_strategies`，显式注入也不生效。

## 4. 策略实现约束

- **必须注册显式名称**：`register("<name>")` 的字符串即 `name` 属性来源，`DEFAULT_MODEL_RECOVERY_ORDER` 以名称索引，**改名即断链**。
- **400 重试边界**：`max_retries` 默认 1，耗尽后 `raise last_err`（重发得到的新异常），便于后续策略基于新异常判定；`can_handle` 优先检查 `err.__cause__`，被包装的异常仍可命中。
- **备用接管准入**：`BackupModelFailoverStrategy` 以 `DEFAULT_FAILOVER_EXCEPTIONS`（httpx / asyncio / LangChain 异常族）为白名单，且要求 `ctx.backup_call` 非 `None`；白名单外的自定义异常**不会**换模型。
- **`build_pipeline` 必须返回元组**：字段类型为 `Tuple[...]`，返回 list 触发 Pydantic 校验失败。

## 5. 适配器约束

- `LangChainStructuredAdapter(method="json_mode")` 走 `_ensure_json_keyword`：若任一条消息 `content` 已含小写 `json` 则不注入，否则把 JSON 输出要求追加到首条 system（无 system 则新建）。这会改变 prompt 指纹，影响缓存命中。
- `method is None` 时不得下传 `method` 关键字，否则部分网关拒绝未知参数。
- `generate_with_tools` 在 `tools` 为空时退化为纯聊天，调用方需保证 schema 兼容。

## 6. 结构化输出约束

`StructuredOutputError` 只在 L1 愈合彻底失败后抛出，是「最后一跳」信号：捕获它即意味着本地修复与原地重试均已耗尽。字段见 [[repos/infra/submodules/模型适配与容灾/data-models]]，动因见 [[repos/infra/submodules/模型适配与容灾/feature-coupling]]，流程见 [[repos/infra/flows/模型调用容灾与降级/主干流程]]，上级 [[repos/infra/submodules/模型适配与容灾/overview]]。
