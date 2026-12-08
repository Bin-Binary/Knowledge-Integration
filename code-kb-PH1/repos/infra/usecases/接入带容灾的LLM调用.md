---
title: 用例 · 接入带容灾的 LLM 调用
type: repo-usecase
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/adapters.py:LangChainStructuredAdapter
confidence: high
status: active
---

# 用例：接入带容灾的 LLM 调用

**角色**：需要稳定模型调用的应用方。
**目标**：把"一次会失败的模型请求"变成"一组可恢复的尝试"，且对上层透明。
**前置**：主模型可用、有可选的备用模型、明确哪些错误算可恢复。

## 主流程

1. 准备主/备 chat model（都满足 LangChain `BaseChatModel`）。
2. 用 `ResilientChatModel` 包裹：传入主调、备调与策略集合。
3. 需要结构化输出时，套 `LangChainStructuredAdapter`（或 `HybridLangChainAdapter` 以兼容不支持原生结构化输出的模型）。
4. 调用方按普通 chat model 使用；恢复过程通过观测埋点观测，不通过返回值判断。

## 关键判断点

| 判断点 | 建议 | 理由 |
|---|---|---|
| 是否配备用模型 | 主模型有 SLA 风险就配 | 无备用时策略退化为重试 |
| 可恢复边界 | 鉴权/参数/配额类一律不可恢复 | 重试只会浪费额度与时间 |
| 是否依赖结构化输出 | 依赖时必开输出自愈 | 模型输出破损是高频失败 |
| 流式 | 强依赖流式则接受"恢复后降级为非流式" | 中途失败重试必然产生重复前缀 |

## 成功判据

- 注入一次可恢复错误（如网关 400）后能自动恢复并返回可用结果。
- 注入一次不可恢复错误（如 401）后立即失败，不发生重试。
- 观测中 attempt 数与实际请求数一致，且能看出最终是否靠备用模型成功。

## 常见失败

| 现象 | 根因 | 处置 |
|---|---|---|
| 重试风暴 | attempt 上限未生效或策略重复消费 | 检查策略是否都返回"已处理" |
| 切备用后能力丢失 | 备用模型不支持工具/结构化输出 | 用 Hybrid 适配器或换等价模型 |
| 恢复成功但数据错 | 输出自愈越界（补了业务字段） | 收紧 healer，仅修结构 |
| 成本翻倍 | 长 prompt 反复重发 | 缩短超时、减少尝试、压缩输入 |

## 相关页面

- 策略与顺序：[[repos/infra/submodules/LLM容灾适配/state-transition]]
- 恢复链路：LLM 容灾自愈流程（待深挖）
- 成本约束：[[repos/infra/submodules/LLM容灾适配/constrains]]
