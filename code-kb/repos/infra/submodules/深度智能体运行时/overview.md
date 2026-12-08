---
title: 深度智能体运行时
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/spec.py:extract_chat_models()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/deepagent/subagents.py:prepare_subagents()
  - sources/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
confidence: medium
status: active
depends-on:
  - infra/模型适配与容灾
---

# infra / 深度智能体运行时 子模块概览
> 本子模块是平台侧「单体 DeepAgent 工作节点」的唯一装配入口：以不可变 `DeepWorkerSpec` 为契约，完成 Backend、工具、技能、AGENTS.md 契约、洋葱中间件链、子智能体与 DeepAgent 图的声明式装配，并把 LangGraph 图包装成面向 AgentPlugin 的执行器（RouteContext → AgentResponse）。

## 模块定义
深度智能体运行时负责实现 infra 层的 DeepAgent 单体工作节点构建与执行：`spec.py` 定义配置规范与模型归一化，`factory.py` 装配并编译图，`runner.py` 提供懒编译执行器，`subagents.py` 装配内部子智能体，`middlewares/registry.py` 提供中间件声明式注册中心。

## 子模块上下文
所属仓 [[repos/infra/overview]] 中，本子模块属「Agent 运行时装配」节点，向下依赖后端沙箱、技能加载、输入净化等兄弟子模块，向上服务于各业务 AgentPlugin。

```mermaid
graph TD
    Self["本子模块: 深度智能体运行时"]
    Self -->|use: 创建工作区与路径规则| BE["兄弟子模块: 后端与权限沙箱(低置信度)"]
    Self -->|use: 技能目录解析| SK["兄弟子模块: 技能加载(低置信度)"]
    Self -->|use: 输入净化/异常映射| SAFE["兄弟子模块: 净化与异常映射(低置信度)"]
    Self -->|use: 高可用模型封装| LLM["兄弟子模块: LLM 韧性调用(低置信度)"]
    Self -->|expose: build_worker / run| AG["业务 AgentPlugin"]
```
兄弟子模块命名基于 import 证据推断，未经外部架构文档确认（低置信度）。

## 模块职责与组织
```mermaid
graph TD
    S["spec: 不可变配置/保留工具名/模型归一化"] --> F["factory: 装配并编译工作节点图"]
    F --> M["middlewares/registry: 中间件声明式注册与链装配"]
    F --> SA["subagents: 子智能体契约注入/工具继承/独立中间件"]
    R["runner: 懒编译执行器与结果规约"] --> F
```

## 名词解释
- 工作节点规格（DeepWorkerSpec）: 冻结的 Pydantic 模型，描述单个 DeepAgent 工作节点的全部可配置项。
- 保留工具名（DEEPAGENTS_RESERVED_TOOL_NAMES）: DeepAgents 原生工具名集合，同名的外部注册工具会被剔除。
- 洋葱中间件链: 按 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 顺序依次构建的 AgentMiddleware 列表。
- effective_ws: 有效工作区根；`backend_profile="ephemeral"` 时强制为 None。
- 兼容门面: `deepagent_runtime.py` 对外统一转发本子模块入口的薄门面。

## 职责边界
**负责:**
- 工作节点的图编译、工具过滤、中间件链与子智能体装配、执行结果规约（置信度:高）

**不负责:**
- Backend 具体实现与权限判定（由 BackendFactory/PathAccessRule 侧负责，置信度:高）
- 模型容灾重试细节（由 ResilientChatModel 负责，置信度:高）
- 业务语义与提示词内容（由各 AgentPlugin 负责，置信度:高）

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| deepagents（第三方） | create_deep_agent 图构建 | — |
| infra.backends.factory | 按 profile 创建工作区后端 | [[repos/infra/api-depend]] |
| protocols.integration | ToolRegistryProtocol / SkillCatalogProtocol 契约 | [[repos/infra/api-depend]] |
| schemas | RouteContext / AgentResponse / AgentStep | [[repos/infra/data-models]] |

## 相关流程
- [[repos/infra/flows/Worker装配与执行链/主干流程]]

## 相关页面

- [[repos/infra/submodules/深度智能体运行时/api-both]]
- [[repos/infra/submodules/深度智能体运行时/feature-coupling]]
- [[repos/infra/submodules/深度智能体运行时/constrains]]
- [[repos/infra/submodules/深度智能体运行时/data-models]]
