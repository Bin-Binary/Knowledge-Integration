---
title: 模型适配与容灾（llm）
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/README.md
  - sources/infra/llm/resilient_model.py:ResilientChatModel._agenerate()
  - sources/infra/llm/resilient_model.py:_execute_pipeline()
  - sources/infra/llm/registry.py:ModelRecoveryRegistry.build_pipeline()
  - sources/infra/llm/adapters.py:HybridLangChainAdapter.generate_with_tools()
  - sources/infra/adapters.py
confidence: high
status: active
depends-on:
  - infra/可观测性与质量治理
---

# 模型适配与容灾（llm）

`llm/` 是高可用模型底座：把「用哪个模型、模型报错怎么办」从业务代码里剥离。上层只声明主模型 + 可选备用模型 + 输出 schema，脏输入清洗、网关抽风重试、模型宕机切换、结构化输出修复全部在本包内消化，对外仍是标准 LangChain `BaseChatModel` 接口。

## 定位与设计原则

1. **三段式可拔插**：输入前置清洗（Stage 1）→ 输出后置自愈（Stage 2）→ 驱动级异常恢复（Stage 3）。三段各自是独立 Protocol，互不感知。
2. **零延迟优先**：能本地 0ms 修好的绝不打备用模型（先剥推理块/围栏再重解析，失败才升级）。
3. **注册表驱动**：策略以 `@ModelRecoveryRegistry.register("name")` 声明，`build_pipeline()` 按 `DEFAULT_MODEL_RECOVERY_ORDER` 实例化，新增策略不改核心类。
4. **透传优先**：`_llm_type` 为 `resilient_<primary._llm_type>`，回调与 `run_manager` 原样下传，保持可观测与生态兼容。

## 模块清单

| 文件 | 职责 |
|---|---|
| `protocols.py` | `ModelRecoveryContext` + 三个 `runtime_checkable` 契约（Input/Output/Strategy） |
| `registry.py` | `register()` 装饰器、`build_pipeline()`、`DEFAULT_MODEL_RECOVERY_ORDER` |
| `resilient_model.py` | `ResilientChatModel`、`_ResilientRunnable`（`bind_tools`/`with_structured_output` 产物）、`_execute_pipeline()` 引擎 |
| `adapters.py` | `LangChainStructuredAdapter` / `HybridLangChainAdapter`，实现系统自有 `StructuredLLMProtocol`、`StreamingLLMProtocol`、`ToolCallingLLMProtocol` |
| `strategies/` | `gateway_400_retry`（原地重发）、`backup_failover`（备用接管）、`input_sanitizers`（UTF-8 控制字符清洗）、`output_healers`（L1 JSON 自愈） |
| `sources/infra/adapters.py` | 向后兼容门面，仅重导出两个适配器 |

## 能力边界（关键）

- **同步路径无容灾**：`_generate()` / `_ResilientRunnable.invoke()` 只做输入清洗后直连主模型；容灾能力仅存在于 async 路径（`_agenerate` / `_astream` / `ainvoke`）。
- **流式路径绕过策略管线**：`_astream` 采用「首 Token 前失败才换备」简化逻辑，不进 `_execute_pipeline`。

## 关联

- 双视角 API：[[repos/infra/submodules/模型适配与容灾/api-both]]
- 特性耦合：[[repos/infra/submodules/模型适配与容灾/feature-coupling]]
- 约束不变量：[[repos/infra/submodules/模型适配与容灾/constrains]]
- 数据结构：[[repos/infra/submodules/模型适配与容灾/data-models]]
- 主流程：[[repos/infra/flows/模型调用容灾与降级/主干流程]]
- 上游装配方：[[repos/infra/submodules/深度智能体运行时/overview]]
- 观测出口：[[repos/infra/submodules/可观测性与质量治理/overview]]
- 依赖方：[[repos/infra/submodules/受控执行后端/overview]]
