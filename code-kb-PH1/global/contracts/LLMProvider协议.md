---
title: LLMProvider协议
type: contract
created: 2026-12-09
updated: 2026-12-09
repo: global
sources:
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/protocols.py:ModelRecoveryStrategyProtocol
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/registry.py
confidence: high
status: partial
contract-kind: rpc
producer:
  - infra
consumer: []
version: v1
---

# 契约：LLMProvider协议
> 上层按 LangChain `BaseChatModel` 面调用 infra 的 `ResilientChatModel`；容灾、清洗、恢复全在 infra 内部完成，对上层不可见。

## 消息/接口标识
- 对外调用面：LangChain `BaseChatModel` 的 `invoke` / `ainvoke`（`ResilientChatModel(BaseChatModel)` 继承而来）。
- 模型寻址：`llm/registry.py` 按模型名解析适配器，替换模型不需改上层代码。
- 内部扩展协议（infra 私有，不越过边界）：`InputSanitizerProtocol`、`OutputPostProcessorProtocol`、`ModelRecoveryStrategyProtocol`。

## Payload Schema
| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| messages | LangChain 消息序列 | 是 | Human/AI/System/Tool 消息 | 复用框架原生消息体，infra 不新增封装 |
| ModelRecoveryContext | dataclass | 是（内部） | 恢复工作台状态 | 记录 attempt 与恢复阶段，详见 [[repos/infra/submodules/LLM容灾适配/data-models]] |
| 恢复策略 | Protocol 实现 | 否 | 注册表内策略 | 决定重试/切换/自愈分支 |

## Producer
[[repos/infra/submodules/LLM容灾适配/overview]] — `ResilientChatModel` 承担主备切换、重试与自愈。

## Consumer
对端待 ingest（上层 `graphs` / `components` 仓）。当前未找到上层调用点证据，`status: partial`。

## 接收方发现证据
上层以 `create_agent(model=...)` 方式注入 LangChain 模型对象；infra 侧凭 `BaseChatModel` 类型即可被框架识别，无显式注册表。

## 使用该契约的流程
DeepAgent 端到端执行流程的模型调用段（[[repos/infra/flows/DeepAgent端到端执行流程/跨边界数据流]]）；LLM 容灾自愈流程（待深挖，见 [[repos/infra/candidate-flow]]）。
