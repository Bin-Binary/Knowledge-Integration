---
title: infra 基础设施层
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/README.md
  - sources/infra/SPEC.md
  - sources/infra/__init__.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/backends/factory.py:BackendFactory.create()
confidence: medium
status: active
depends-on: []
---

# infra 基础设施层

`infra` 是 LangGraph 应用的**基础设施层单包**：把「模型怎么调、工具怎么注册、Agent 怎么装配、文件与命令怎么被约束、异常怎么翻译成可判定的失败上下文」全部沉淀为可复用底座，供上层 `graphs`/`components` 直接依赖，而不必各自重写容灾与护栏。

一句话定位：**确定性大脑（受控后端 + 声明式异常映射）+ 自主化特种兵（深度智能体运行时 + 工具自发现）** 的底层基座。

> [!info] 页面口径
> 本页按目录级事实描述「有哪些能力、边界在哪」；调用顺序与分支细节见各子模块页与流程页。README 中的部分模块路径与当前目录结构存在漂移，本知识库**以代码为准**（见 [[repos/infra/architecture#目录结构]]）。

## 模块定义

- 输入：上层业务给定的 Worker 规格（模型、工具、技能目录、后端 profile）、运行期会话上下文。
- 输出：一个装配完成、带容灾与护栏的 DeepAgent 运行时对象，以及结构化的执行结果 / 失败上下文。
- 不负责：业务意图拆解、节点间状态机编排（属 `graphs`）、领域工具的业务语义（属 `components`）。

## 模块职责与组织

| 职责域 | 落地目录 | 关键文件 | 子模块页 |
|---|---|---|---|
| 模型适配与调用容灾 | `llm/`、`adapters.py` | `resilient_model.py`、`strategies/*` | [[repos/infra/submodules/模型适配与容灾/overview|子模块设计]] |
| 深度智能体运行时装配 | `deepagent/` | `spec.py`、`factory.py`、`runner.py`、`subagents.py` | [[repos/infra/submodules/深度智能体运行时/overview|子模块设计]] |
| 受控执行后端（文件/命令/路径） | `backends/` | `factory.py`、`filesystem.py`、`sandbox.py`、`permissions.py`、`encoding_fallback.py` | [[repos/infra/submodules/受控执行后端/overview|子模块设计]] |
| 横切治理中间件 | `deepagent/middlewares/`、`middlewares/`(兼容转发) | `bridge.py`、`telemetry.py`、`context_window.py`、`tool_sanitizer.py`、`registry.py` | [[repos/infra/submodules/横切治理中间件/overview|子模块设计]] |
| 声明式异常体系与映射 | 根级 | `exceptions.py`、`default_exception_specs.py`、`registry_exception_mapper.py` | [[repos/infra/submodules/异常体系与映射/overview|子模块设计]] |
| 工具、技能与 MCP 扩展 | `tools/`、`skills/`、`mcp/` | `registry.py`、`git_tools.py`、`think_tools.py`、`catalog_loader.py`、`tool_provider.py` | [[repos/infra/submodules/工具与扩展注册/overview|子模块设计]] |
| 可观测性与质量治理 | `observability/`、根级、`vector/` | `core.py`、`legacy_context.py`、`sanitization_pipeline.py`、`quality_evaluator.py` | [[repos/infra/submodules/可观测性与质量治理/overview|子模块设计]] |

## 名词解释

- **DeepWorkerSpec**：Worker 的声明式规格对象（模型选型、工具集合、技能/MCP 接入、后端 profile 等），是「配置进、运行时出」的唯一入参契约，见 [[repos/infra/submodules/深度智能体运行时/overview|子模块设计]]。
- **Backend（受控后端）**：对文件系统与本地命令执行的收敛封装；所有上层工具的读写与执行都必须经由它，否则视为越权。
- **Guard（护栏）**：`permissions.WorkspacePathGuard` + `sandbox` 内的规则检查，负责把「路径越界、危险命令、超时、超大输出」变成显式失败而非静默放行。
- **Middleware（横切中间件）**：以洋葱模型包裹模型调用与工具调用的治理单元（遥测、上下文压缩、工具参数清洗、异常守卫）。
- **Registry（注册表）**：工具/策略/异常映射的可扩展注册点，通过装饰器或目录扫描做自发现，避免上层硬编码清单。
- **FailureContext**：异常映射的产物——把任意底层异常翻译为带 `error_code`、可判定的失败上下文，再由运行时包装为 `DeepAgentExecutionError`。

## 模块上下文

```mermaid
graph LR
    subgraph Upstream["上层（依赖 infra）"]
        G["graphs 编排层"]
        C["components 领域组件"]
    end
    subgraph Infra["infra 基础设施层"]
        RT["deepagent 运行时"]
        LLM["llm 适配与容灾"]
        BE["backends 受控后端"]
        MW["横切治理中间件"]
        EX["异常映射"]
        REG["工具/技能/MCP 注册"]
        OBS["可观测性与质量"]
    end
    subgraph External["外部系统"]
        GW["LLM 网关 / 模型服务"]
        FS["工作区文件系统"]
        SH["本地 shell"]
        MCP["MCP Servers"]
        QD["Qdrant 向量库"]
        OTEL["OTel / HTML 图表面板"]
    end
    G -->|use| RT
    C -->|use| REG
    C -->|use| BE
    RT -->|use| LLM
    RT -->|use| MW
    RT -->|use| EX
    LLM -->|provide| GW
    BE -->|provide| FS
    BE -->|provide| SH
    REG -->|provide| MCP
    OBS -->|provide| OTEL
    OBS -->|use| QD
```

## 职责边界

**在边界内**：模型调用的重试/降级/结构化输出修复；Worker 装配；文件与命令的权限收敛；异常的声明式翻译；工具与技能的注册与参数清洗；遥测与质量评估。

**在边界外**：业务节点组织与状态持久化（`graphs`）、领域工具的业务实现（`components`）、Prompt 的业务含义、模型服务端行为（本层只做客户端侧容灾）。

## 依赖边界

- 依赖上游框架：`deepagents` / `langgraph` / `langchain-core` 的 Agent 与中间件协议（`deepagent/factory.py`、`deepagent/middlewares/*`）。
- 依赖外部服务：LLM 网关（OpenAI 兼容）、可选 Qdrant、可选 MCP Server。
- **打包元数据缺失**：仓库内无 `pyproject.toml` / `setup.py` / `requirements.txt`，依赖版本与安装方式无法从代码确认，标记为待补充（见 [[global/architecture/coverage#已知盲区 / 未解析链接]]）。

## 相关流程

- [[repos/infra/flows/Worker装配与执行链/主干流程]]
- [[repos/infra/flows/模型调用容灾与降级/主干流程]]
- [[repos/infra/flows/异常映射与失败上下文/主干流程]]
- [[repos/infra/flows/受控文件读写与路径校验/主干流程]]
- [[repos/infra/flows/沙箱命令执行与护栏/主干流程]]
- [[repos/infra/flows/工具聚合与注册发现/主干流程]]

## 相关契约

- [[global/contracts/DeepWorkerSpec装配契约]]
- [[global/contracts/工具供给契约]]
- [[global/contracts/失败上下文契约]]
