---
title: 运行时配置规范
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/spec.py:ResilientChatModel
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/subagents.py
confidence: medium
status: active
depends-on:
  - infra/运行时工厂与执行器
  - infra/子智能体装配与中间件链
  - infra/模型适配器
---

# infra / 运行时配置规范 子模块概览
> 以 frozen 数据类 `DeepWorkerSpec` 为唯一配置真相源，声明一个 worker 的全部可配项：身份、模型与灾备模型、工具集、技能目录、中间件装配、系统提示词来源。配置在编译期定型、运行期只读。

## 模块定义

运行时配置规范负责定义 `infra` 中「一个 DeepAgent worker 是什么形状」的不可变描述契约：`DeepWorkerSpec` 及其值对象（模型选择、工具白名单、技能来源、中间件清单、提示词模板），并提供 `ResilientChatModel` 这一配置侧模型包装类型，供工厂与运行器原样消费。

## 子模块上下文

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 运行时配置规范"]
    Self -->|"被读取装配"| Factory["运行时工厂与执行器"]
    Self -->|"中间件清单/提示词"| SubAgents["子智能体装配与中间件链"]
    Self -->|"model / backup_model 字段"| Adapt["模型适配器"]
    Self -->|"工具白名单"| Tools["工具自发现注册"]
```

- 所属仓：[[repos/infra/overview]]，「模块职责与组织」中的 `deepagent/` 能力域节点。
- 仓库级逻辑视图：[[repos/infra/architecture]]。
- 关键性质：spec **只声明不执行**——本子模块无 IO、无副作用，避免配置层与执行层耦合。

## 模块职责与组织

```mermaid
graph TD
    Spec["DeepWorkerSpec: worker 不可变描述"] --> Id["身份单元: name / description"]
    Spec --> ModelSel["模型单元: model / backup_model"]
    Spec --> ToolSel["工具单元: 工具白名单与保留名约束"]
    Spec --> SkillSel["技能单元: 技能目录来源"]
    Spec --> MwSel["中间件单元: 中间件类型清单与顺序"]
    Spec --> PromptSel["提示词单元: 系统提示词 / AGENTS.md 来源"]
```

单元之间无运行时交互，仅被上游工厂同时读取；顺序敏感项（中间件清单）以**列表顺序**表达语义。

## 名词解释

- `DeepWorkerSpec`：worker 的不可变配置描述（frozen 数据类），编译期一次性定型。
- `ResilientChatModel`：带韧性语义的聊天模型配置包装，供灾备切换与重试策略读取。
- 保留名过滤：内建工具名不可被扩展 provider 覆盖，装配期剔除冲突项。

## 职责边界

**负责：**
- 定义 worker 配置字段、默认值与字段间一致性约束。
- 承载模型、灾备模型、工具、技能、中间件、提示词的声明式描述。

**不负责：**
- 依据 spec 创建具体对象、装配中间件洋葱序（由 [[repos/infra/submodules/运行时工厂与执行器/overview]] 负责，置信度:高）。
- AGENTS.md 占位符渲染（由 [[repos/infra/submodules/子智能体装配与中间件链/overview]] 负责，置信度:高）。
- 模型客户端实例化与供应商协议（由 [[repos/infra/submodules/模型适配器/overview]] 负责，置信度:中）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| 第三方 `pydantic` / `dataclasses` | frozen 数据类与校验 | [[repos/infra/api-depend]] |
| 第三方 `langchain-core` | 聊天模型类型约束（`ResilientChatModel` 基类） | [[repos/infra/api-depend]] |

跨仓依赖不进 submodule，仅记此处与 `depends-on` 边。

## 相关流程

- 候选流程「Worker 编译装配流」（spec → 工厂 → 运行器）：见 [[repos/infra/candidate-flow]]（流程页待 deep-dive stage 生成）。
