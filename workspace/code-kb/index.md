---
title: infra 代码知识库
type: index
repo: global
created: 2026-12-08
updated: 2026-12-08
sources: []
confidence: high
status: active
---

# infra 代码知识库

## 知识库概览

本库收录工作区 `sources/infra`（Python 基础设施包）的首版代码知识库：一个面向 LangGraph/DeepAgents 应用的底层能力包，把模型容灾、Agent 装配、受控文件/命令、工具与 MCP/技能扩展、可观测性与向量存储收敛成 25 个稳定导出符号。
规模：**1 个仓库、6 个子模块（5~6 件套）、3 条深挖流程（各 6 件套）、9 个仓级页、2 个全局页**。
最该先读的三页：[[repos/infra/overview]]（它是什么、不负责什么）→ [[repos/infra/architecture]]（八条能力线怎么排）→ [[global/architecture/system-architecture]]（三条正交主线与设计取舍）。
最该警惕的一条：**仓内无构建清单、无测试**，所有结论均为静态源码阅读所得，行为正确性未经运行验证。

## 阅读路径

| 你想知道 | 走这条链 |
|---|---|
| 这个包到底提供什么能力 | [[repos/infra/overview]] → [[repos/infra/api-surface]] |
| 我要改一个模型调用行为 | [[repos/infra/submodules/llm容灾适配/overview]] → [[repos/infra/flows/llm调用容灾链/主干流程]] → [[repos/infra/flows/llm调用容灾链/分支主题]] |
| 我要新增一个 Agent / 调中间件顺序 | [[repos/infra/submodules/deepagent运行时/overview]] → [[repos/infra/flows/worker构建与中间件装配/主干流程]] |
| 我要限制 Agent 能碰哪些文件/命令 | [[repos/infra/submodules/受控后端与沙箱/overview]] → [[repos/infra/flows/受控文件与命令执行/主干流程]] → [[repos/infra/submodules/受控后端与沙箱/constrains]] |
| 我要接一个新工具 / MCP server / 技能 | [[repos/infra/submodules/工具与扩展接入/overview]] → [[repos/infra/submodules/工具与扩展接入/api-both]] |
| 我要加监控指标或调 sink | [[repos/infra/submodules/可观测性与向量存储/overview]] → [[repos/infra/submodules/可观测性与向量存储/api-both]] |
| 我要改错误码 / 失败语义 | [[repos/infra/submodules/异常映射与净化质量/overview]] → [[repos/infra/submodules/异常映射与净化质量/data-models]] |
| 改这个字段会波及谁 | 各子模块 `feature-coupling.md`，汇总见 [[repos/infra/architecture]] |
| 知识库还有哪些没挖到 | [[global/architecture/coverage]] |

## 页面总览

### 全局（工作区层）

- [[global/architecture/system-architecture]] —— 系统架构叙事（编译期/运行期/兼容期 + 五项设计取舍）
- [[global/architecture/coverage]] —— 覆盖记录、待接合边、盲区

### 仓库层（infra）

- 地形：[[repos/infra/overview]]、[[repos/infra/architecture]]
- 契约与规格：[[repos/infra/api-surface]]、[[repos/infra/api-depend]]、[[repos/infra/data-models]]、[[repos/infra/constraints]]、[[repos/infra/specifications]]、[[repos/infra/glossary]]
- 流程索引：[[repos/infra/candidate-flow]]

| 子模块 | 概览 | 接口 | 耦合 | 约束 | 数据 |
|---|---|---|---|---|---|
| DeepAgent 运行时 | [[repos/infra/submodules/deepagent运行时/overview]] | [[repos/infra/submodules/deepagent运行时/api-both]] | [[repos/infra/submodules/deepagent运行时/feature-coupling]] | [[repos/infra/submodules/deepagent运行时/constrains]] | [[repos/infra/submodules/deepagent运行时/data-models]] |
| LLM 容灾适配 | [[repos/infra/submodules/llm容灾适配/overview]] | [[repos/infra/submodules/llm容灾适配/api-both]] | [[repos/infra/submodules/llm容灾适配/feature-coupling]] | [[repos/infra/submodules/llm容灾适配/constrains]] | [[repos/infra/submodules/llm容灾适配/data-models]] |
| 受控后端与沙箱 | [[repos/infra/submodules/受控后端与沙箱/overview]] | [[repos/infra/submodules/受控后端与沙箱/api-both]] | [[repos/infra/submodules/受控后端与沙箱/feature-coupling]] | [[repos/infra/submodules/受控后端与沙箱/constrains]] | [[repos/infra/submodules/受控后端与沙箱/data-models]] |
| 工具与扩展接入 | [[repos/infra/submodules/工具与扩展接入/overview]] | [[repos/infra/submodules/工具与扩展接入/api-both]] | [[repos/infra/submodules/工具与扩展接入/feature-coupling]] | [[repos/infra/submodules/工具与扩展接入/constrains]] | [[repos/infra/submodules/工具与扩展接入/data-models]] |
| 可观测性与向量存储 | [[repos/infra/submodules/可观测性与向量存储/overview]] | [[repos/infra/submodules/可观测性与向量存储/api-both]] | [[repos/infra/submodules/可观测性与向量存储/feature-coupling]] | [[repos/infra/submodules/可观测性与向量存储/constrains]] | [[repos/infra/submodules/可观测性与向量存储/data-models]] |
| 异常映射与净化质量 | [[repos/infra/submodules/异常映射与净化质量/overview]] | [[repos/infra/submodules/异常映射与净化质量/api-both]] | [[repos/infra/submodules/异常映射与净化质量/feature-coupling]] | [[repos/infra/submodules/异常映射与净化质量/constrains]] | [[repos/infra/submodules/异常映射与净化质量/data-models]] |

### 流程（深挖六件套）

| 流程 | 主干 | 调用树 | 分支 | 数据 | 跨边界 | 自查 |
|---|---|---|---|---|---|---|
| LLM 调用容灾链 | [[repos/infra/flows/llm调用容灾链/主干流程]] | [[repos/infra/flows/llm调用容灾链/调用树]] | [[repos/infra/flows/llm调用容灾链/分支主题]] | [[repos/infra/flows/llm调用容灾链/数据结构]] | [[repos/infra/flows/llm调用容灾链/跨边界数据流]] | [[repos/infra/flows/llm调用容灾链/自查报告]] |
| Worker 构建与中间件装配 | [[repos/infra/flows/worker构建与中间件装配/主干流程]] | [[repos/infra/flows/worker构建与中间件装配/调用树]] | [[repos/infra/flows/worker构建与中间件装配/分支主题]] | [[repos/infra/flows/worker构建与中间件装配/数据结构]] | [[repos/infra/flows/worker构建与中间件装配/跨边界数据流]] | [[repos/infra/flows/worker构建与中间件装配/自查报告]] |
| 受控文件与命令执行 | [[repos/infra/flows/受控文件与命令执行/主干流程]] | [[repos/infra/flows/受控文件与命令执行/调用树]] | [[repos/infra/flows/受控文件与命令执行/分支主题]] | [[repos/infra/flows/受控文件与命令执行/数据结构]] | [[repos/infra/flows/受控文件与命令执行/跨边界数据流]] | [[repos/infra/flows/受控文件与命令执行/自查报告]] |

## 关键结论速览

1. **容灾单点**：`ResilientChatModel` 是唯一容灾点（清洗→直调→策略接力），`build_worker()` 刻意丢弃 `backup_model` 以免嵌套重试。
2. **安全在装配期**：`BackendFactory.create()` 只返回已加固后端；路径白名单 + 符号链接防护 + Shell 开关均在实例内部固定。
3. **协议优先**：异常自带 `ClassifiableErrorProtocol` 时跳过全部规则；工具/技能走 `runtime_checkable` Protocol，`infra` 不 import 上层实现。
4. **流式不可回滚**：首 Token 后不再切备用，宁可抛错不拼流。
5. **可观测断点**：策略命中/切换无结构化指标，只有日志文本（见 [[global/architecture/coverage]]）。

## 维护

- 写入历史：[[log]]
- 增量约定：本库为追加式维护；`index.md` 与 [[global/architecture/system-architecture]] 是唯一允许综合重写的两页（ingest 收尾）。
