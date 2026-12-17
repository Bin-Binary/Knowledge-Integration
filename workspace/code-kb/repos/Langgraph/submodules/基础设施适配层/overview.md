---
title: 基础设施适配层
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/契约与协议层
  - Langgraph/配置与预算治理
---

# Langgraph / 基础设施适配层 子模块概览
> 本子模块是 Langgraph 仓的**外部世界适配面**：把模型供应商、文件系统、工具与 MCP、技能文档、向量库、深度子代理运行器、事件总线收敂到 `protocols/` 协议之后。
> 八个子域（`infra/llm`、`infra/backends`、`infra/tools`、`infra/mcp`、`infra/skills`、`infra/vector`、`infra/deepagent`、`infra/event_bus`）各自独立，统一以「工厂 + 协议 + 注册表」三件套向上暴露。
> 上层（领域能力组件、图中间件）只依赖协议，不依赖具体供应商 SDK。

## 模块定义
基础设施适配层负责实现 Langgraph 仓中「**模型调用、IO 后端、工具聚合、外部集成、检索与事件通道**」的适配与韧性封装，使上层业务决策逻辑与具体外部依赖解耦。

## 子模块上下文
```mermaid
graph TD
    Self["本子模块: 基础设施适配层"]
    Self -->|实现其协议| 契约["兄弟子模块: 契约与协议层"]
    Self -->|读取配置/预算卡| 配置["兄弟子模块: 配置与预算治理"]
    装配["兄弟子模块: 装配与接入网关"] -->|工厂构造与注入| Self
    领域["兄弟子模块: 领域能力组件"] -->|按协议调用| Self
    治理["兄弟子模块: 运行时治理与持久化"] -->|复用同一总线与可观测设施| Self
```
- 在仓级 [[repos/Langgraph/overview]] 中对应第八层 `infra/**`（26 个子域，本组取其中 8 个适配类子域）。
- 不归属本组的 `infra/budget`（→ 配置与预算治理）、`infra/checkpoint`、`infra/maintenance`、`infra/observability`、`infra/cybernetics`（→ 运行时治理与持久化），边界见 [[repos/Langgraph/submodules/运行时治理与持久化/overview]]。

## 模块职责与组织
```mermaid
graph TD
    LLM["infra/llm: adapters / protocols / registry / resilient_model / strategies(7 策略)"]
    BE["infra/backends: factory / filesystem / sandbox / permissions / verification / encoding_fallback"]
    TL["infra/tools: registry(AggregatedToolRegistry) + memory/git/readonly_fs/skill_doc/think/cybernetics 工具集"]
    MCP["infra/mcp: client_manager / tool_provider"]
    SK["infra/skills: catalog_loader / skill_loader"]
    VC["infra/vector: local_embedder / qdrant_store"]
    DA["infra/deepagent: factory / pool / runner / spec / subagents + middlewares(7 件)"]
    EB["infra/event_bus: bus(AsyncEventBus) / schemas(EventBusCatalog)"]
    TL --> MCP
    TL --> SK
    DA --> TL
    DA --> LLM
    EB --> TL
```
- **工具聚合**：`AggregatedToolRegistry`（`infra/tools/registry.py`）实现 `ToolRegistryProtocol`，通过 `ToolProviderSpec` / `ToolProviderCatalog` / `ToolProviderProtocol` 把内置工具与 MCP 工具、技能工具聚合为统一工具表。
- **模型韧性**：`infra/llm/resilient_model.py` + `strategies/*`（`backup_failover`、`chunked_structured`、`gateway_400_retry`、`input_sanitizers`、`output_healers`、`tool_call_chunking_nudge`、`_truncation_utils`）。
- **子代理运行器**：`infra/deepagent/{factory,pool,runner,spec,subagents}.py` 与 `middlewares/{bridge,compaction,context_window,prompts,registry,telemetry,tool_sanitizer}.py`，被池化子代理链复用（另见 `infra/middlewares/deepagent_*.py` 的图级同名中间件挂载壳）。

## 名词解释
- **ToolProviderSpec / ToolProviderCatalog**：工具提供者的声明式描述与清单，用于按需装配与开关工具。
- **AggregatedToolRegistry**：多来源工具的聚合注册表，对上暴露统一 `ToolRegistryProtocol`。
- **ResilientModel**：对底层模型的结构化输出韧性封装，失败时按策略链重试/降级/修链。
- **DeepAgentPool**：池化子代理运行器，按 spec 克隆上下文窗口与中间件后并发执行子任务。
- **SkillCatalog**：技能文档目录加载器，向工具集提供按需可读的技能文档。
- **AsyncEventBus**：进程内异步事件总线，承载知识沉淀与反思类事件。
- 其余术语见 [[repos/Langgraph/glossary]]。

## 职责边界
**负责：**
- 模型适配器注册与选择、结构化输出韧性策略链。
- 文件系统/沙箱/权限/写后校验等 IO 后端实现。
- 工具定义与聚合、MCP 客户端管理、技能目录加载、向量检索接入。
- 深度子代理的工厂、池、运行器与运行期中间件。
- 进程内事件总线的发布/订阅实现与事件目录。

**不负责：**
- 协议本身的定义（由 [[repos/Langgraph/submodules/契约与协议层/overview]] 负责，置信度：高）。
- 何时调用哪个策略、如何判失败（由 [[repos/Langgraph/submodules/领域能力组件/overview]] 负责，置信度：高）。
- 预算卡的取值与收紧（由 [[repos/Langgraph/submodules/配置与预算治理/overview]] 负责，置信度：高）。
- 检查点持久化与 GC 调度（由 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 负责，置信度：高）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langchain_core.tools`（`BaseTool`） | 工具对象契约 | [[repos/Langgraph/api-depend]] |
| `langchain-mcp-adapters>=0.1.0`（可选） | MCP 工具协议接入 | [[repos/Langgraph/api-depend]] |
| Qdrant | 向量存储与检索 | [[repos/Langgraph/api-depend]] |
| 模型供应商 SDK / 网关 | 对话与结构化输出 | [[repos/Langgraph/api-surface]] |
| 本地文件系统与运行期数据目录 | 文件后端与技能/向量落盘 | [[repos/Langgraph/api-depend]] |

## 相关流程
- [[repos/Langgraph/flows/池化通用子代理执行链/主干流程]]
- [[repos/Langgraph/flows/预算两层解析与运行期收紧/主干流程]]
- [[repos/Langgraph/flows/检查点断点恢复与续跑/主干流程]]
- [[repos/Langgraph/flows/运行期数据治理与遥测/主干流程]]

配套成员页：[[repos/Langgraph/submodules/基础设施适配层/api-both]]、[[repos/Langgraph/submodules/基础设施适配层/feature-coupling]]、[[repos/Langgraph/submodules/基础设施适配层/state-transition]]、[[repos/Langgraph/submodules/基础设施适配层/constrains]]、[[repos/Langgraph/submodules/基础设施适配层/data-models]]。
