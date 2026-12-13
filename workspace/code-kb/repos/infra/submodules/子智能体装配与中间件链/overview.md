---
title: 子智能体装配与中间件链
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/subagents.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/middlewares/deepagent_bridge.py
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
confidence: medium
status: active
depends-on:
  - infra/运行时配置规范
  - infra/运行时工厂与执行器
  - infra/横切治理中间件
---

# infra / 子智能体装配与中间件链 子模块概览
> 把「配置 + 工具 + 技能 + 提示词模板」组装成 `create_deep_agent()` 可直接消费的实参：渲染 AGENTS.md 占位符、按清单顺序套中间件洋葱、按 agent 名过滤工具集。

## 模块定义

子智能体装配与中间件链负责实现 `infra` 中「从声明到可执行 agent 图实参」的组装职责：解析并渲染提示词模板中的占位符、按 `DeepWorkerSpec` 的中间件清单构建有序洋葱链、依据 agent 名做工具保留名过滤与裁剪，最终产出一份完整的 agent 构造参数集合。

## 子模块上下文

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 子智能体装配与中间件链"]
    Spec["运行时配置规范"] -->|配置| Self
    Self -->|组装入参| Fac["运行时工厂与执行器"]
    Self -->|复用中间件实例| MW["横切治理中间件"]
    Self -->|工具集裁剪| Tools["工具自发现注册"]
    Self -->|技能虚拟根| Skills["技能目录加载与桥接"]
```

- 所属仓：[[repos/infra/overview]]（`deepagent/` 能力域）。
- 仓库级逻辑视图：[[repos/infra/architecture]]。
- 本子模块是**编译期**角色：不发起 LLM 调用，只构造图实参。

## 模块职责与组织

```mermaid
graph TD
    U["装配单元: 汇总 spec/工具/技能"] --> P["提示词渲染单元: AGENTS.md 占位符渲染"]
    U --> T["工具裁剪单元: 按 agent 名过滤 + 保留名剔除"]
    U --> S["技能注入单元: 技能虚拟根 /skills"]
    P --> MW["中间件洋葱单元: 按清单顺序组装"]
    T --> MW
    S --> MW
    MW --> Out["产出: create_deep_agent() 实参"]
```

## 名词解释

- **AGENTS.md 占位符渲染**：提示词模板中的占位符在装配期被替换为工具清单、技能清单、运行约束等动态内容。
- **中间件洋葱链**：请求自外向内穿过中间件、响应自内向外返回的有序链；顺序由清单列表位置决定。
- **工具保留名过滤**：内建工具名优先，扩展 provider 冲突项在装配期被剔除。

## 职责边界

**负责：**
- 提示词模板渲染与占位符替换。
- 中间件列表 → 有序洋葱链的组装。
- 按 agent 名裁剪工具集并剔除保留名冲突。

**不负责：**
- 中间件自身实现（归 [[repos/infra/submodules/横切治理中间件/overview]]，置信度:高）。
- 工具发现与注册（归第 3 组主题「工具自发现注册」 `tools/registry.py`，置信度:高）。
- 图实例创建与运行（归 [[repos/infra/submodules/运行时工厂与执行器/overview]]，置信度:高）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| 第三方 `deepagents` | `create_deep_agent()` 实参协议 | [[repos/infra/api-depend]] |
| 第三方 `langchain` 消息/工具类型 | 工具与提示词类型契约 | [[repos/infra/api-depend]] |

## 相关流程

- 候选流程「Worker 编译装配流」：见 [[repos/infra/candidate-flow]]。
- 候选流程「技能发现与渐进式披露流」：同上。
