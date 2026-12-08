---
title: infra 概览
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - __init__.py:__all__
  - README.md
  - SPEC.md
  - deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - llm/resilient_model.py:ResilientChatModel
  - backends/factory.py:BackendFactory.create()
confidence: high
status: active
depends-on:
  - langchain_core
  - deepagents
---

# infra 概览

> `infra` 是面向 LangGraph/DeepAgents 应用的**基础设施包**：向下把模型网关、宿主文件系统、Shell 沙箱、MCP、技能目录、引擎遥测收敛为受控能力，向上以少量稳定符号（`__init__.py` 的 25 项 `__all__`）供业务与 Agent 直接装配。它不实现业务流，只提供"可拔插 + 可容错 + 可观测 + 有安全边界"的底座。
> 首次接入请先读本页 → [[repos/infra/architecture]] → 具体子模块。

## 模块定义

`infra` 负责为上层 Agent 应用提供 LLM 交互适配与统一容灾、DeepAgents 运行时装配、受控文件/命令后端、工具自发现注册、MCP 与技能扩展、可观测性与向量存储，以及声明式异常映射与输入净化质量闸门。

## 模块职责与组织

```mermaid
graph TD
    L["llm容灾适配<br/>ResilientChatModel 三段式容灾"] --> B["受控后端与沙箱<br/>WorkspacePathGuard + Guarded*Backend"]
    R["deepagent运行时<br/>Spec→Factory→Runner 装配"] --> L
    R --> B
    R --> T["工具与扩展接入<br/>ToolProviderCatalog / MCP / SkillCatalog"]
    L --> O["可观测性与向量存储<br/>log_execution / metrics / sinks / Qdrant"]
    R --> O
    E["异常映射与净化质量<br/>异常族→FailureContext + 净化/评分"] --> L
    E --> R
```

| 子模块 | 源码目录 | 职责 |
|---|---|---|
| [[repos/infra/submodules/llm容灾适配/overview]] | `llm/`、`adapters.py` | 模型适配双件套 + `ResilientChatModel`（清洗→直调→策略接力） |
| [[repos/infra/submodules/deepagent运行时/overview]] | `deepagent/`、`middlewares/`（兼容层） | `DeepWorkerSpec` 声明 → 编译 LangGraph → 平台 `AgentPlugin` 驱动 |
| [[repos/infra/submodules/受控后端与沙箱/overview]] | `backends/` | `BackendProfile` 画像、路径白名单守卫、Shell 沙箱、编码兜底 |
| [[repos/infra/submodules/工具与扩展接入/overview]] | `tools/`、`mcp/`、`skills/` | 工具自发现注册、MCP 客户端与工具注入、技能目录授权 |
| [[repos/infra/submodules/可观测性与向量存储/overview]] | `observability/`、`vector/` | 上下文绑定、执行日志、指标与 sink、本地嵌入与 Qdrant 检索 |
| [[repos/infra/submodules/异常映射与净化质量/overview]] | 顶层 5 文件 | 异常族、声明式映射、净化管道、两级质量评估 |

## 上下文依赖

```mermaid
graph TD
    subgraph App["上层应用 / Agent 业务节点"]
        BIZ["业务图节点 · 平台 AgentPlugin"]
    end
    subgraph Infra["infra 本仓"]
        I["infra 公共装配面<br/>(__init__ 25 exports)"]
    end
    subgraph Ext["外部依赖"]
        LC["langchain_core"]
        DA["deepagents"]
        MCP["langchain_mcp_adapters / fastmcp"]
        VEC["qdrant_client"]
        GW["模型网关 / 第三方 API"]
    end
    BIZ -->|use| I
    I -->|use| LC
    I -->|use| DA
    I -->|use| MCP
    I -->|use| VEC
    I -->|use| GW
```

## 职责边界

**负责:**

- 模型调用容灾（备用切换、网关 400 改写重试、结构化输出自愈）与输入字符清洗
- Agent 运行时的装配与驱动（含中间件洋葱链默认序 `guard → telemetry → context_window → tool_sanitizer`）
- 宿主侧访问安全：路径白名单、符号链接防护、Shell 开关与超时
- 失败语义标准化（`FailureContext`）与点分错误码
- 遥测绑定、执行耗时日志、熵指标、HTML 图表 sink、向量检索

**不负责:**

- 业务流程编排与提示词内容（由上层应用负责，置信度:高）
- `FailureContext` / `ClassifiableErrorProtocol` 的**类型定义**（归 `schemas/recovery`、`protocols/recovery`，置信度:中——由子模块页声明，未在本仓取证）
- 模型服务的部署与配额（归模型网关，置信度:高）

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langchain_core` | `BaseChatModel`/`Runnable`/`BaseTool` 契约 | [[repos/infra/api-depend]] |
| `deepagents` | `create_deep_agent`、`BackendProtocol`、原生工具与中间件 | [[repos/infra/api-surface]] |
| `langchain_mcp_adapters` | MCP 客户端与工具转换 | [[repos/infra/api-depend]] |
| `qdrant_client` | 向量集合写入与检索 | [[repos/infra/api-depend]] |
| 模型网关 | chat/stream/结构化输出与错误码 | [[repos/infra/flows/llm调用容灾链/主干流程]] |

## 相关流程

- [[repos/infra/flows/llm调用容灾链/主干流程]] —— 一次 LLM 调用的三级容灾
- [[repos/infra/flows/worker构建与中间件装配/主干流程]] —— 从 `DeepWorkerSpec` 到可执行图
- [[repos/infra/flows/受控文件与命令执行/主干流程]] —— 文件/命令的守卫判定与降级
- 全量流程清单：[[repos/infra/candidate-flow]]

## 已知缺口

- 仓内**无** `pyproject.toml` / `setup.py` / `requirements`（仅 `README.md`、`SPEC.md` 与源码），构建与依赖版本无据可查。详见 [[repos/infra/specifications]] 与 [[global/architecture/coverage]]。
