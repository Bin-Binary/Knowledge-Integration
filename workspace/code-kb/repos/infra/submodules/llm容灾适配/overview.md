---
title: llm容灾适配（infra/llm）子模块概览
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - llm/resilient_model.py:ResilientChatModel
  - llm/protocols.py:ModelRecoveryContext
  - llm/registry.py:ModelRecoveryRegistry.build_pipeline()
  - llm/adapters.py:HybridLangChainAdapter
confidence: high
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

## 模块定义
全系统与大模型交互的唯一底层驱动与容灾底座（SSOT），向下封装原生 `BaseChatModel`（ChatOpenAI/LiteLLM），向上对业务完全透明。

## 职责与组织
- 调度核心：`resilient_model.py` 的 `ResilientChatModel` 与 `_ResilientRunnable`，拦截 `_agenerate`/`_astream`/`bind_tools`/`with_structured_output`。
- 契约层：`protocols.py` 三段正交协议（Input/Output/Recovery）+ 可变载荷上下文。
- 装配层：`registry.py` 装饰器登记 + 顺序装配管线。
- 插件层：`strategies/` 四个策略，单文件 ≤70 行。

## 上下文依赖
上游为原生模型驱动与 Pydantic/LangChain Core；下游被 Intent/Planner/RAG、DeepAgent 主图、子智能体消费。

## 职责边界
只做「输入清洗 → 输出自愈 → 异常恢复」；不承载业务语义、不做图级业务兜底（归 `ExceptionRecoveryProtocol`）。

## 依赖边界
依赖 `infra.exceptions`（StructuredOutputError 等）与 `infra.observability.log_execution`，不依赖任何业务包。

## 相关流程
调用链：sanitize → primary_call → 结构化自愈 → 策略管线（400 原地重发 → 异构切备）。详见 [[repos/infra/architecture]]；仓库总览见 [[repos/infra/overview]]。
