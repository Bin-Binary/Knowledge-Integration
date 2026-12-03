---
type: component
view: implementation
title: Internal Knowledge Engine
updated: 2024-05-20
sources:
  - path: components/internal_knowledge/protocols.py:InternalKnowledgeEngineProtocol
tags:
  - component
  - knowledge-engine
  - protocol
  - five-view-model
aliases:
  - 内部知识引擎
  - InternalKnowledgeEngineProtocol
---

# Internal Knowledge Engine

本页定义 Langgraph 系统的**内部知识引擎协议** `InternalKnowledgeEngineProtocol`，描述四阶闭合回路的抽象契约。所有具体实现必须遵循此接口。

> [!important] 契约锚点
> 本组件受 [[langgraph-system-spec]] §2.2 "内部知识引擎闭环" 约束，全链路以 [[pipeline-envelope]] 为唯一传输载体（黑板模式）。

## 四阶闭合回路

| 阶段 | 方法 | 输入 | 输出 | 说明 |
|------|------|------|------|------|
| 运用 (Application) | `resolve()` | 用户问题 + 已有知识 | `remaining_gap` | 评估问题求解结果，产出剩余缺口 |
| 采集 (Acquisition) | `acquire()` | `SourceURI` | `Information` | 按 URI 截取原子信息单元 |
| 组织 (Organization) | `organize()` | `Information` | 结构化知识 | 过滤→特征提取→关系建模→本体聚拢 |
| 存储 (Storage) | `save()` / `retrieve()` | 结构化知识 | 持久化确认 / 召回结果 | 持久化写入与记忆召回 |

## 依赖倒置约束

```python
# ✅ 正确：通过协议接口引用
engine: InternalKnowledgeEngineProtocol

# ❌ 错误：直接依赖具体实现
engine: ConcreteKnowledgeEngine
```

> [!warning] DIP 强制声明
> 所有调用方**必须**通过 `protocols/` 中的接口引用知识引擎，禁止 import 任何实现类。违反此约束视为架构违规，详见 [[langgraph-system-spec]] §3.2。

## 双向链接契约

| 关系 | 目标页面 | 说明 |
|------|----------|------|
| governed-by | [[langgraph-system-spec]] | SPEC §2.2 定义四阶回路契约 |
| relates-to | [[pipeline-envelope]] | 全链路以 PipelineEnvelope 为传输载体 |
| relates-to | [[master-agent-state]] | `remaining_gap` 字段回写至主控状态 |

> [!tip] 扩展指南
> 新增知识源或存储后端时，仅需实现 `InternalKnowledgeEngineProtocol` 对应方法，无需修改调用方代码。注册逻辑由 DI 容器统一管理。
