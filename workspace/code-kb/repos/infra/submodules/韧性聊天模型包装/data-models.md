---
title: 韧性聊天模型包装
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py
confidence: low
status: active
---

# 数据模型：韧性聊天模型包装
> 无持久化 schema；数据模型是「消息序列 → ChatResult」的透传契约，外加内部策略配置。

## 数据模型清单
| 模型 | 性质 | 定义位置 | 用途 |
|---|---|---|---|
| 消息序列 | LangChain 消息对象列表 | LangChain 契约 | 单次生成输入 |
| `ChatResult` | LangChain 返回结构 | LangChain 契约 | 单次生成输出 |
| 韧性策略配置 | 内存配置（重试上限、续推开关/上限） | `deepagent/spec.py` 相关字段 | 决定包装行为 |

## 结构定义
```text
ChatResult
 ├─ generations[]        # 候选生成
 │   ├─ message          # AIMessage（含 content / tool_calls）
 │   └─ generation_info  # finish_reason 等
 └─ llm_output           # provider 元信息
```

## 字段说明
| 字段（逻辑名） | 语义 | 约束 |
|---|---|---|
| `finish_reason` | 结束原因 | 伪终止判据的输入之一 |
| `content` | 生成文本 | 本层不得改写语义 |
| 重试上限 | 单次调用可重试次数 | 有限常数 |
| 续推上限 | 允许追加调用次数 | 有限常数，与重试分开计量 |

## 生命周期
- 全部为单次调用内对象；策略配置随 `DeepWorkerSpec` 冻结。
- 无长生命周期对象状态机，不设 `state-transition.md`。
