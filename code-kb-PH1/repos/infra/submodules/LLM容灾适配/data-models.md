---
title: LLM 容灾适配 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/llm/protocols.py:ModelRecoveryContext
  - sources/infra/llm/strategies/input_sanitizers.py
  - sources/infra/llm/strategies/output_healers.py
confidence: high
status: active
---

# 数据结构

结论先行：核心结构只有一个 `ModelRecoveryContext`（dataclass），它是**策略间唯一共享状态**。看懂它的七个字段，就理解了容灾的可编排性从哪来。

## ModelRecoveryContext

定义于 `sources/infra/llm/protocols.py`，作为策略链的工作台。

| 字段 | 语义 | 谁写 | 谁读 |
|---|---|---|---|
| `scene` | 调用场景标识（用于选择策略与埋点归类） | 包装层 | 所有策略、观测 |
| `last_error` | 最近一次错误对象 | 包装层/策略 | 策略判定、终态错误上报 |
| `messages` | 当前待发送消息（可被清洗策略改写） | 输入清洗、重试策略 | 下一次调用 |
| `kwargs` | 调用参数（温度、工具、结构化 schema 等） | 清洗/重试策略 | 下一次调用 |
| `primary_call` | 主模型调用入口（可调用对象） | 包装层 | 首次与重试 |
| `backup_call` | 备用模型调用入口 | 包装层 | 切换策略 |
| `attempt` | 已尝试次数 | 包装层/策略 | 终止判定、埋点 |

要点：

- **字段可变、实例不可共享**：每次调用新建一个 context，不跨调用复用；因此无线程安全问题，也无历史污染。
- `primary_call`/`backup_call` 是**可调用对象而非模型实例**，这让"切换目标"只需改字段，不必换对象引用（否则观测与缓存会错乱）。

## 策略协议

策略需回答两个问题：**能不能处理这个错误**、**处理后上下文变成什么**。协议本身只约束"是否已消化"这一返回语义，不约束具体动作，因此同一错误可以被"改消息重试"或"换模型"两种方式处理。

## 相关结构

| 结构 | 位置 | 用途 |
|---|---|---|
| 清洗规则集 | `strategies/input_sanitizers.py` | 输入侧纯函数集合 |
| 自愈规则集 | `strategies/output_healers.py` | 输出侧结构修复 |
| 结构化适配结果 | `llm/adapters.py` | 解析成功/失败信号驱动 healer |

契约对接：模型提供方声明见 [[global/contracts/LLMProvider协议]]；跨模块结构汇总见 [[repos/infra/data-models]]。
