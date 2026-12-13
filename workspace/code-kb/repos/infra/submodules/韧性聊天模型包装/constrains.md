---
title: 韧性聊天模型包装
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py
  - sources/infra/exceptions.py
confidence: medium
status: active
---

# 约束：韧性聊天模型包装
> 核心约束：**契约透传不变形**、**续推必须有限**、**中断不得被吞**。

## 输入约束
- 必须传入一个已构造好的 chat 模型实例；本层不做 provider 判定与构造。
- 重试上限、续推次数上限必须显式且有限。
- 消息序列由调用方拥有，本层只读不改（清洗归清洗管道）。

## 运行时约束
- 必须继承/实现 LangChain chat 模型抽象，`_generate` 返回合规 `ChatResult`，否则会被 `create_deep_agent()` 拒绝。
- 续推是**追加调用**，必须在次数上限内终止，并与重试预算分开计量。
- 实例可被同一请求内多次调用；跨请求共享时不得积累状态。

## 失败与降级
- 重试耗尽后抛出经异常映射层规范化的错误，不抛 provider 原始异常。
- `GraphInterrupt` 必须透传，不得视为可重试错误。
- 续推仍不完整时应返回当前最佳结果并标记不完整（低置信度：标记方式待核）。

## 禁止项
- 禁止无限续推（会造成成本失控）。
- 禁止在包装层修改消息内容或改写模型输出语义。
- 禁止绕过本层直接调用底层模型实例（否则韧性语义失效）。
