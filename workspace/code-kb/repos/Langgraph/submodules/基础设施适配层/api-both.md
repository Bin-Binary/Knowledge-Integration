---
title: 基础设施适配层
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/infra/tools/registry.py:AggregatedToolRegistry
  - repos/Langgraph/infra/tools/registry.py:ToolProviderProtocol
  - repos/Langgraph/infra/tools/registry.py:ToolProviderSpec
  - repos/Langgraph/infra/mcp/client_manager.py:McpClientManager
  - repos/Langgraph/infra/skills/catalog_loader.py:SkillCatalog
  - repos/Langgraph/infra/deepagent/pool.py:DeepAgentPool
  - repos/Langgraph/infra/event_bus/bus.py:AsyncEventBus
  - repos/Langgraph/infra/llm/resilient_model.py:ResilientModel
confidence: medium
status: active
---

# 接口：基础设施适配层
> 以「工厂 + 协议 + 注册表」三件套向上暴露八类外部适配能力，上层只按 `protocols/` 协议调用。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `AggregatedToolRegistry`（`infra/tools/registry.py`） | 类，实现 `ToolRegistryProtocol` | 聚合内置工具、MCP 工具与技能工具，对上暴露统一工具表 | `ToolProviderSpec` 清单 | 工具集合（`BaseTool`） | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| `ToolProviderProtocol` / `ToolProviderSpec` / `ToolProviderCatalog` | `Protocol` + 数据类 | 声明「谁能提供工具」，供装配期按清单开关 | provider 声明 | 工具提供者实例 | — |
| `McpClientManager`（`infra/mcp/client_manager.py`） | 类 | 管理 MCP 客户端连接，向工具提供者供数；单点失败不影响其它来源 | MCP 配置 | 客户端/工具 | [[repos/Langgraph/api-depend]] |
| `SkillCatalog`（`infra/skills/catalog_loader.py`） | 类 | 扫描并加载技能文档目录，供技能工具按需读取 | 技能根目录 | 目录条目 | `SkillCatalogProtocol` |
| `ResilientModel`（`infra/llm/resilient_model.py`）+ `strategies/*` | 类 + 策略链 | 结构化输出韧性封装：备份切换、分块结构化、网关 400 重试、输入消毒、输出修链等 | 消息与结构化目标 | 结构化结果 | — |
| `DeepAgentPool`（`infra/deepagent/pool.py`） | 类 | 池化子代理：按 spec 克隆运行期中间件并并发执行子任务 | 子任务 spec | 子任务结果 | — |
| `AsyncEventBus` / `EventBusCatalog`（`infra/event_bus`） | 类 | 进程内异步发布/订阅通道与事件目录 | 事件名与载荷 | 订阅回调 | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| 文件系统后端（`infra/backends/{factory,filesystem,sandbox,permissions,verification,encoding_fallback}.py`） | 工厂 + 校验器 | 提供受限文件读写、沙箱路径、权限判定与写后校验 | 路径与内容 | 读写结果/校验结论 | — |
| 向量检索（`infra/vector/{local_embedder,qdrant_store}.py`） | 类 | 本地嵌入与 Qdrant 存取，供知识检索中间件召回 | 文本/查询 | 向量与命中条目 | [[repos/Langgraph/api-depend]] |

> 精确签名（形参名与默认值）**以源码为准**：本页只固化「谁对外、职责是什么」；单点函数级签名与调用链见对应 flows 页。

## 调用方
- 本仓装配期：`app/assembly/stages/03_tools.py`（`McpClientManager`、`SkillCatalog`、`AggregatedToolRegistry`、`IntegrationManifest`）、`04_agents_pool.py`（`DeepAgentPool`、`register_generic_pool_workers`）、`01_core_infra.py`（经 `app/llm_factory.build_adapter_pool` 取适配器）。
- 本仓运行期：[[repos/Langgraph/flows/池化通用子代理执行链/主干流程]]、[[repos/Langgraph/flows/预算两层解析与运行期收紧/主干流程]]、[[repos/Langgraph/flows/运行期数据治理与遥测/主干流程]]。
- 上层只依赖协议：见 [[repos/Langgraph/submodules/契约与协议层/overview]] 与 [[repos/Langgraph/api-depend]]。
