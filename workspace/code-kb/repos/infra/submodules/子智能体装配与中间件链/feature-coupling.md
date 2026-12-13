---
title: 子智能体装配与中间件链 · 特性耦合
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/subagents.py
  - sources/infra/middlewares/deepagent_bridge.py
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
confidence: medium
status: active
---

# 特性耦合：子智能体装配与中间件链
> 装配层是多个能力的交汇点：任一上游产物的形态变化都会在此静默改变 agent 行为。

## 耦合关系图

```mermaid
flowchart LR
    B([本子模块]) -- 配置 --> F1[运行时配置规范]
    B -- 直接调用 --> F2[工具自发现注册]
    B -- 直接调用 --> F3[技能目录加载]
    B -- 协议级耦合 --> F4[deepagents create_deep_agent 实参]
    F5[横切治理中间件] -- 实例注入 --> B
```

## 耦合的特性

- **运行时配置规范**：耦合点 = 中间件清单顺序、工具白名单、提示词来源。见 [[repos/infra/submodules/运行时配置规范/overview]]。
- **工具自发现注册**：耦合点 = `get_tools_for_agent(agent_name)` 的返回集合；裁剪与保留名剔除在此生效。
- **技能目录加载与桥接**：耦合点 = 技能虚拟根 `/skills` 与技能清单渲染。
- **deepagents 实参协议**：协议级耦合——实参字段/类型变化需同步装配层（低置信度：未逐字段核对）。
- **横切治理中间件**：耦合点 = 中间件实例的构造签名与协议（`deepagent_bridge` 桥接）。

## 耦合方式

| 机制 | 说明 | 方向 |
|---|---|---|
| 配置 | 中间件清单与工具白名单 | spec → 装配 |
| 直接调用 | 调用工具注册表与技能加载器 | 装配 → 上游 |
| 协议级耦合 | `create_deep_agent()` 实参 schema | 双向（第三方升级需同步） |

## 解耦边界与注意

- **牵连点**：改占位符语法 → 提示词模板、渲染器、单测三处；改工具名 → 裁剪表与内建保留名。
- **同步检查**：新增中间件必须同时登记到 spec 清单并验证洋葱位置；新增 agent 名必须同步工具可见性配置。
- **外部知识缺失**：中间件清单的默认装配顺序与是否强制注入某些中间件，源码未确证（低置信度）。
