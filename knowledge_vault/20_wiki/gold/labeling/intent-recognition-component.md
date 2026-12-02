---
type: component
view: implementation
title: Intent Recognition Component
updated: 2024-05-20
sources:
  - path: components/intent/hybrid_recognizer.py
tags:
  - component
  - intent
  - recognition
  - five-view-model
aliases:
  - 意图识别组件
  - HybridRecognizer
---

# Intent Recognition Component

本页描述 Langgraph 主控图中 `intent_recognition` 节点的**具体实现组件** `HybridRecognizer`，负责将用户输入解析为结构化意图。

> [!important] 契约锚点
> 本组件是 [[master-graph-flow]] 中 `intent_recognition` 节点的实现体，受 [[langgraph-system-spec]] §2.1 拓扑约束。

## 识别策略

`HybridRecognizer` 采用混合识别策略，依次尝试以下方法直至获得高置信度结果：

1. **规则匹配**：基于预定义正则与关键词的快速路径
2. **LLM 分类**：调用大模型进行语义意图分类
3. **兜底标记**：以上均失败时标记为 `UNKNOWN`，交由 `recovery_node` 处理

## 中间件集成

> [!note] entry_middlewares 洋葱层
> 意图识别前自动执行 `entry_middlewares` 洋葱层，包括：
> - 输入清洗与长度校验
> - `trace_id` 注入
> - 历史上下文压缩（防止 token 溢出）

## 输出契约

| 字段 | 类型 | 说明 |
|------|------|------|
| `intent_type` | `str` | 意图类别标识（如 `QA`, `TASK`, `CHITCHAT`） |
| `confidence` | `float` | 置信度分数 [0.0, 1.0] |
| `extracted_entities` | `dict` | 从输入中提取的实体键值对 |
| `raw_input` | `str` | 原始用户输入（用于审计） |

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| part-of | [[master-graph-flow]] | 作为 intent_recognition 节点的实现 |
| depends-on | [[langgraph-system-spec]] | 识别策略与输出格式受 SPEC §2.1 约束 |
| relates-to | [[master-agent-state]] | 将 `IntentResult` 写入状态的 `intent` 字段 |

> [!warning] 兜底安全声明
> `UNKNOWN` 意图**不会**直接进入 `routing` 节点，而是触发 `recovery_node` 的"仅恢复环境"路径，防止无效路由导致下游异常。
