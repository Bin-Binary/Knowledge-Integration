---
title: 异常体系与声明式映射 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py:AgentBusinessError
  - sources/infra/registry_exception_mapper.py
  - sources/infra/default_exception_specs.py
confidence: medium
status: active
---

# 数据结构

结论先行：两个结构撑起整个机制——**异常分类（异常对象上的分类能力）**与**映射规格（规则表里的一条记录）**。前者是输入契约，后者是输出契约。

## 输入侧：异常分类

| 要素 | 语义 |
|---|---|
| 异常类型 | 分类的主键，继承 `AgentBusinessError` 即进入业务异常族 |
| 消息 | 人类/模型可读描述，需含稳定前缀以便规则匹配 |
| 分类属性 | 供映射器直接读取的显式分类信息（避免靠字符串猜） |

设计取向：**显式分类优于消息解析**。能通过类型/属性表达的，不要用关键字匹配。

## 输出侧：映射规格（ExceptionMappingSpec）

| 字段（概念） | 语义 | 是否契约 |
|---|---|---|
| `error_code` | 稳定分类标识，`域.子域.原因` | 是（跨仓） |
| `message` / `message_template` | 面向人与模型的技术描述，可含参数占位 | 是 |
| `recoverable` | 是否值得重试 | 是（容灾依赖） |
| `suggested_action` | 给 agent 的纠正建议（如"改用工作区内相对路径"） | 是（工具出口） |
| `severity` / `category` | 告警分级与归类 | 弱契约（观测消费） |

> 精确字段名以 `registry_exception_mapper.py` 为准；本页只固定语义分层，避免字段改名导致文档失真。

## 规则表结构

| 要素 | 说明 |
|---|---|
| 匹配条件 | 异常类型 + 可选上下文/消息特征 |
| 规格 | 命中后返回的输出结构 |
| 注册顺序 | 决定同特异性下的优先关系（后注册优先） |

## 结构关系

```mermaid
classDiagram
    class AgentBusinessError
    class ExceptionMappingSpec
    class Mapper
    class FallbackSpec
    AgentBusinessError --> Mapper : 作为输入
    Mapper --> ExceptionMappingSpec : 命中规则输出
    Mapper --> FallbackSpec : 未命中兜底
```

## 与全局的关系

错误码作为跨仓契约在 [[global/contracts/工具调用协议]] 中被消费方引用；字段级汇总见 [[repos/infra/data-models]]。
