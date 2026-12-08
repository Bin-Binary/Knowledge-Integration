---
title: infra 代码知识库 · 导览
type: index
repo: global
created: 2026-12-09
updated: 2026-12-09
sources: []
confidence: high
status: active
---

# infra 代码知识库 · 导览

## 知识库概览
本库当前只覆盖一个仓：`sources/infra`（Python 包，约 60+ 个模块、4.7k 行有效代码）。它是 Agent 系统的**确定性基座**——把文件/命令的受控访问、DeepAgent 运行时装配、LLM 容灾、工具与技能装载、可观测性这些"易变且易错"的底层能力收在一层，向上给 `graphs`/`components` 提供稳定入口，自身不反向依赖上层。全局视角 68 页、覆盖 7 个子模块与 1 条端到端流程，已深挖部分均带 `path:func()` 源码证据。

## 业务与领域地图
当前仅有一个领域：**运行时基座域**（执行面 + 容灾面 + 扩展面 + 观测面）。

- 执行面：受控文件后端与路径安全、DeepAgent 运行时装配、横切中间件链——决定"一次 agent 运行怎么被装配与约束"。
- 容灾面：LLM 容灾适配——主备切换、重试、自愈，向上仍伪装成普通 LangChain 模型。
- 扩展面：工具/技能/MCP 三件套——能力如何被发现、按权限下发。
- 观测面：可观测性与向量检索——零侵入埋点与检索能力。
- 横切：异常体系与声明式映射——把底层异常收敛成业务错误码。

上层域（编排/组件）尚未 ingest，因此本库对这些域只有单向推断，见 [[global/architecture/coverage]]。

## 系统与仓库
- [[repos/infra/overview]] — 基础设施层，四层隔离最底层；挖掘深度：地形 + 7 子模块六件套 + 1 流程六件套已深挖。
  - 架构与分层：[[repos/infra/architecture]]｜对外入口：[[repos/infra/api-surface]]｜依赖方向：[[repos/infra/api-depend]]
  - 数据结构：[[repos/infra/data-models]]｜约束账本：[[repos/infra/constraints]]｜规格落地：[[repos/infra/specifications]]
  - 成本：[[repos/infra/resource-analysis]]｜人机接触面：[[repos/infra/human-interfaces]]｜术语：[[repos/infra/glossary]]
- 全局：[[global/architecture/coverage]]（挖到哪、缺哪、盲区）｜契约：[[global/contracts/工具调用协议]]、[[global/contracts/LLMProvider协议]]、[[global/contracts/技能装载协议]]

## 子模块速查
| 子模块 | 入口页 |
|---|---|
| 受控文件后端与路径安全 | [[repos/infra/submodules/受控文件后端与路径安全/overview]] |
| DeepAgent 运行时装配 | [[repos/infra/submodules/DeepAgent运行时装配/overview]] |
| 横切中间件链 | [[repos/infra/submodules/横切中间件链/overview]] |
| LLM 容灾适配 | [[repos/infra/submodules/LLM容灾适配/overview]] |
| 异常体系与声明式映射 | [[repos/infra/submodules/异常体系与声明式映射/overview]] |
| 工具、技能与 MCP 扩展 | [[repos/infra/submodules/工具技能与MCP扩展/overview]] |
| 可观测性与向量检索 | [[repos/infra/submodules/可观测性与向量检索/overview]] |

## 核心流程
已深挖：**DeepAgent 端到端执行流程**——从 `build_worker()` 装配、中间件链准入/洗白/裁剪/埋点，到 `run()` 执行与收尾。入口 [[repos/infra/flows/DeepAgent端到端执行流程/主干流程]]，逐层展开见 [[repos/infra/flows/DeepAgent端到端执行流程/调用树]]、[[repos/infra/flows/DeepAgent端到端执行流程/分支主题]]、[[repos/infra/flows/DeepAgent端到端执行流程/数据结构]]、[[repos/infra/flows/DeepAgent端到端执行流程/跨边界数据流]]、[[repos/infra/flows/DeepAgent端到端执行流程/自查报告]]。

待深挖（已在清单登记）：LLM 容灾自愈流程、工具技能与 MCP 装载流程 → [[repos/infra/candidate-flow]]。

## 用例入口
- [[repos/infra/usecases/构建并运行DeepAgentWorker]]
- [[repos/infra/usecases/接入带容灾的LLM调用]]
- [[repos/infra/usecases/让agent安全操作文件与命令]]

## 怎么用这个库
1. 先读本页 + [[repos/infra/overview]] 建立地形。
2. 改代码前查 [[repos/infra/api-surface]] 与 [[repos/infra/api-depend]]，确认没越过四层隔离。
3. 影响面判断从契约页出发（`producer`/`consumer`），再看 [[global/architecture/coverage]] 的待接合边。
4. 结论有疑问就回源码：每页 `sources` 都是 `path:func()` 形式的耐用锚点。
