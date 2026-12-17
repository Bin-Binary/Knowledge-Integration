---
title: 基础设施适配层
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/infra/tools/registry.py:AggregatedToolRegistry
  - repos/Langgraph/infra/mcp/client_manager.py:McpClientManager
  - repos/Langgraph/infra/llm/resilient_model.py:ResilientModel
  - repos/Langgraph/infra/backends/sandbox.py:sandbox()
confidence: medium
status: active
---

# 约束：基础设施适配层
> 适配层的四条硬约束：**只实现协议不外泄实现**、**外部集成单点容错**、**结构化输出必走韧性封装**、**IO 必须经沙箱与校验**。

## 需求约束（必须满足）
| 编号 | 约束 | 证据/来源 | 违反后果 |
|---|---|---|---|
| R1 | 上层只允许依赖 `protocols/`（`ToolRegistryProtocol`、`SkillCatalogProtocol` 等），不得 import 具体适配器内部实现 | `AggregatedToolRegistry` 实现 `ToolRegistryProtocol`；装配阶段按协议注入 | 依赖倒置失效、替换供应商成本扩散 |
| R2 | 外部集成（MCP、模型供应商、向量库）须单点容错：单个来源失败不得阻断其它来源 | `infra/mcp/client_manager.py` 客户端管理与工具提供者隔离设计 | 单点故障放大为全链路不可用 |
| R3 | 结构化输出调用必须经 `ResilientModel` 策略链封装，不得直连裸模型 | `infra/llm/resilient_model.py` + `strategies/*` | 解析失败直接抛错，无重试/修链/降级 |
| R4 | 文件类 IO 必须经 `infra/backends` 的沙箱、权限与写后校验，不得裸用 `open` | `infra/backends/{sandbox,permissions,verification}.py` | 越界读写、写后不一致无感知 |

## 实现约束
| 编号 | 约束 | 说明 |
|---|---|---|
| I1 | 工具来源统一由 `ToolProviderSpec`/`ToolProviderCatalog` 声明，聚合结果由 `AggregatedToolRegistry` 单一出口暴露 | 禁止绕过注册表直接暴露 `BaseTool` |
| I2 | `langchain-mcp-adapters>=0.1.0` 是**可选依赖**，缺失时 MCP 工具须静默降级为空集而非启动失败 | 见 `api-depend` 依赖声明与实际 import 位置 |
| I3 | 深代理运行器中间件与图级中间件为两套壳（`infra/deepagent/middlewares/*` 与 `infra/middlewares/deepagent_*`），改动须双侧同步 | 详见 [[repos/Langgraph/submodules/基础设施适配层/feature-coupling]] |
| I4 | 适配器实例按装配阶段构造、进程内复用；池化子代理并发时须克隆各自上下文窗口，禁止共享可变会话状态 | `infra/deepagent/pool.py` 的池语义 |
| I5 | 连接类资源（MCP 客户端、Qdrant）须随进程 lifespan 释放 | 见 [[repos/Langgraph/submodules/装配与接入网关/overview]] |

## 已知缺陷与风险
| 编号 | 风险 | 影响 | 置信度 |
|---|---|---|---|
| D1 | 可选依赖缺失被静默吞掉（MCP/向量库不可用表现为"工具为空"而非显式错误） | 排障成本高，易被误判为业务缺陷 | 中 |
| D2 | 同名深代理中间件双份维护，存在行为分叉风险 | 图级与运行器级策略不一致 | 中 |
| D3 | 策略链的触发顺序与幂等性缺乏文档说明（未读 `strategies/*` 实现体） | 修改策略链可能引入重复副作用 | 低 |
| D4 | `infra/**` 26 个子域中多数实现体尚未逐一取证 | 本页结论基于文件布局 + 调用方证据 | 中 |

## 跨页引用
- 全仓横切约束见 [[repos/Langgraph/constraints]]；依赖声明见 [[repos/Langgraph/api-depend]]；数据模型见 [[repos/Langgraph/submodules/基础设施适配层/data-models]]。
