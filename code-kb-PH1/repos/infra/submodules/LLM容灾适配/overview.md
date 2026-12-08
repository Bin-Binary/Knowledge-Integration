---
title: LLM 容灾适配 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/strategies/backup_failover.py
  - sources/infra/llm/strategies/gateway_400_retry.py
  - sources/infra/llm/strategies/input_sanitizers.py
  - sources/infra/llm/strategies/output_healers.py
confidence: high
status: active
depends-on:
  - infra/可观测性与向量检索
  - infra/异常体系与声明式映射
---

# LLM 容灾适配

结论先行：`infra/llm` 用一个**策略链包装器** `ResilientChatModel` 把"模型调用"从"一次 HTTP 请求"升级为"一组可编排的恢复动作"：输入清洗 → 主调 → 400 网关重试 → 备用模型接管 → 输出自愈。上层拿到的仍是标准 chat model 接口。

## 定位与边界

- 属于 `infra` 层：只认 LangChain `BaseChatModel` 协议，不认识业务场景。
- **只处理可恢复故障**：网络抖动、限流、网关 400、上游返回非法 JSON。鉴权/配额耗尽等不可恢复错误直接上抛，交由上层决定。
- 不做 prompt 工程：它改的是"消息的可发送形态"与"输出的可解析形态"，不改业务意图。

## 成员构成

| 文件 | 职责 |
|---|---|
| `llm/resilient_model.py` | `ResilientChatModel`：容灾主循环，持有策略列表 |
| `llm/protocols.py` | `ModelRecoveryContext`（场景、错误、消息、kwarg、主/备调用、attempt）与策略协议 |
| `llm/registry.py` | 模型/策略注册与解析 |
| `llm/adapters.py` | `LangChainStructuredAdapter`、`HybridLangChainAdapter`：结构化输出适配 |
| `llm/strategies/input_sanitizers.py` | 输入侧修复（非法字符、超长、格式） |
| `llm/strategies/gateway_400_retry.py` | 网关 400 类错误的重试策略 |
| `llm/strategies/backup_failover.py` | 主模型失败后切备用模型 |
| `llm/strategies/output_healers.py` | 输出侧 JSON/结构自愈 |
| `sanitization_pipeline.py` | 通用清洗管道，供输入/输出侧复用 |

> 顶层 `infra/adapters.py` 只是 5 行兼容门面，真实实现在 `infra/llm/adapters.py`。

成员详页：[[repos/infra/submodules/LLM容灾适配/api-both]]｜[[repos/infra/submodules/LLM容灾适配/feature-coupling]]｜[[repos/infra/submodules/LLM容灾适配/state-transition]]｜[[repos/infra/submodules/LLM容灾适配/constrains]]｜[[repos/infra/submodules/LLM容灾适配/data-models]]

## 设计要点

1. **策略共享同一上下文**：`ModelRecoveryContext` 是可变的工作台——策略可以改消息、换调用目标、递增 `attempt`，下一个策略看到的是上一个策略的副作用结果。
2. **顺序敏感**：便宜的策略在前（清洗、400 重试），昂贵的容灾在后（切备用模型）。顺序写死在包装层，不给调用方自定义。
3. **对上层透明**：调用方只看到成功结果或最终异常；中间恢复过程通过观测埋点暴露，不通过返回值暴露。

## 依赖关系

- 上游：[[repos/infra/submodules/DeepAgent运行时装配/overview]]（模型在装配期被包裹）
- 横向：[[repos/infra/submodules/可观测性与向量检索/overview]]（记录每次 attempt）、[[repos/infra/submodules/异常体系与声明式映射/overview]]（最终失败的错误码）
- 流程：LLM 容灾自愈流程（待深挖）｜所属仓库：[[repos/infra/overview]]
