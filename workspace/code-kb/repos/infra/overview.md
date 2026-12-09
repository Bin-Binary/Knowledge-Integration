---
title: infra 概览
type: overview
created: 2026-12-10
updated: 2026-12-10
repo: infra
confidence: medium
status: active
sources:
  - sources/infra/README.md
  - sources/infra/__init__.py
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate()
  - sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES
---

# infra 概览
> `infra` 是 LangGraph / LangChain 应用的基础设施层：向下屏蔽 `deepagents`、`langchain` 原生接口与模型网关缺陷，向上以包门面 `infra/__init__.py` 统一导出受控后端、DeepAgent 运行时、异常映射、可观测性、工具/技能/MCP 与向量能力。
> 上下文边界：本仓**不含**任何具体业务 Agent 或业务流水线，只提供可复用底座；业务方通过 `DeepWorkerSpec` + `DeepAgentWorkerRunner` 装配自己的 Worker。
> 最重要入口：`infra.deepagent.DeepAgentWorkerRunner`（运行时）、`infra.backends.BackendFactory`（受控后端的唯一创建口）。

## 模块定义
infra 负责实现 LangGraph 应用底层基础设施（LLM 适配与容灾、DeepAgents 运行时与受控后端、横切中间件、异常映射、可观测性、工具/技能/MCP 注册、向量存储）等相关业务，通过标准化协议与声明式配置达致高横向扩展性与强纵向向后兼容性。

## 模块职责与组织

```mermaid
graph TD
    Facade["包门面 __init__.py: 统一导出公共 API, 注入 PYTHONUTF8=1"] --> Runtime["deepagent 运行时: DeepWorkerSpec / Factory / Runner, 编译 LangGraph 图"]
    Facade --> Backends["backends 受控后端: ephemeral / wiki_restricted / local_sandbox + 路径安全守卫"]
    Facade --> Adapters["adapters LLM 适配: 结构化输出 / 流式+工具调用"]
    Facade --> Exceptions["exceptions + registry_exception_mapper: 声明式异常标准化"]
    Facade --> Observability["observability: contextvars 上下文绑定 / 脱敏日志 / 状态发射"]
    Facade --> Skills["skills: 技能目录加载与权限隔离"]
    Facade --> Mcp["mcp: 客户端连接池与工具提供者"]
    Runtime --> Backends
    Runtime --> Middlewares["middlewares 正交中间件: 容灾 / JSON 修复 / 窗口折叠 / 入参归一化 / 遥测"]
    Runtime --> Skills
    Runtime --> Tools["tools: @register_provider 自发现工具目录 (含受控 Git 工具)"]
    Runtime --> Mcp
    Tools --> Middlewares
    Exceptions --> Middlewares
    Observability --> Middlewares
    Facade --> Vector["vector: 本地向量化 + Qdrant 适配"]
```

## 名词解释
- **backend profile**：受控后端档位，取值 `ephemeral`（纯内存 `StateBackend`）、`wiki_restricted`（知识库三阶段目录，`gold`/`release` 只读）、`local_sandbox`（解锁原生文件系统工具与 `execute` Shell）。
- **WorkspacePathGuard**：工作区路径安全守卫，以 `allowed_roots` 白名单 + 敏感文件黑名单 + 声明式 `PathAccessRule` 三重校验拦截越权访问。
- **DeepWorkerSpec**：不可变（frozen）Worker 配置规范，声明后端档位、工作区根、允许路径、Shell 开关与超时、技能目录、递归限制及内层滑动窗口策略。
- **ResilientChatModel**：统一容灾模型包装，集中承载网关瞬态 400 原地重发与主备模型切换，避免主/子智能体重复容灾代码。
- **GLOSSARY 占位**：本仓术语定义将在补充阶段汇总至 [[repos/infra/glossary]]（待创建，由 supplements stage 生成）。

## 模块上下文

```mermaid
graph TD
    subgraph Infra_Group [infra]
        Infra["infra 基础设施层"]
    end
    subgraph Business [上层业务]
        Agent["业务 Agent / AgentPlugin"]
        Pipeline["知识闭环流水线"]
    end
    subgraph ThirdParty [第三方框架]
        DeepAgents["deepagents: create_deep_agent / BackendProtocol / SandboxBackendProtocol"]
        LangChain["langchain: BaseChatModel / Runnable / ToolMessage"]
        Qdrant["Qdrant / sentence-transformers"]
    end
    Agent -->|use| Infra
    Pipeline -->|use| Infra
    Infra -->|use| DeepAgents
    Infra -->|use| LangChain
    Infra -->|use| Qdrant
    classDef infraStyle fill:#f9f,stroke:#333,stroke-width:2px,stroke-dasharray: 5 5;
    class Infra infraStyle;
```

**依赖的外部接口:**
- `deepagents`：`create_deep_agent()` 图编译、`BackendProtocol`（同步/异步文件系统契约）、`SandboxBackendProtocol`、`StateBackend`、原生中间件 `AgentMiddleware`；由本仓 `backends/filesystem.py`、`backends/sandbox.py`、`deepagent/subagents.py` 全量实现或挂载（置信度: 高，见 README 与 `backends/factory.py` 导入）。
- `langchain`：`BaseChatModel`、`Runnable` 管道、`ToolMessage`/`ModelRequest`/`ToolCallRequest`；被 `adapters.py`、`middlewares/*` 包裹，跨出 `infra/` 边界的数据一律转为平台自有 Pydantic 模型（置信度: 高）。
- `Qdrant` 与 `sentence-transformers`：向量存取与本地向量化（`vector/`）（置信度: 中，仅据 README 描述与目录清单推断，未逐行核验）。
- 对外提供接口详见 [[repos/infra/api-surface]]（待创建，由 supplements stage 生成）。

## 职责边界

**负责:**
- 受控文件系统/沙箱后端的创建与路径安全校验（`BackendFactory`、`WorkspacePathGuard`）。
- DeepAgent Worker 的规范定义、中间件链装配与 LangGraph 图编译、执行与轨迹提取。
- LLM 调用的统一容灾、JSON 容错修复、异常声明式映射与脱敏。
- 可观测性上下文绑定、多智能体遥测、工具/技能/MCP 自发现注册、向量化与质量评估。

**不负责:**
- 具体业务域 Agent、业务提示词与业务流程编排（由上层业务仓负责，置信度: 高——本仓无业务路由/业务节点实现）。
- 知识库三阶段目录的**内容生产与发布**（本仓只做只读保护，发布由组织流水线负责，置信度: 高，见 `WIKI_THREE_STAGE_RULES` 注释）。
- 模型服务本身的可用性（仅做失败切换与重试，不含服务端部署，置信度: 中）。
- 构建打包/依赖管理配置（仓内无 `pyproject.toml`/`setup.py`/`requirements.txt`，依赖由宿主环境提供，置信度: 中——`glob` 未命中，但安装方式未在仓内文档化）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `deepagents`（第三方框架） | 图编译、后端协议、原生中间件 | [[repos/infra/api-depend]]（待创建） |
| `langchain` / `langchain-mcp-adapters`（第三方框架） | 模型抽象、Runnable 管道、MCP 适配 | [[repos/infra/api-depend]]（待创建） |
| Qdrant / sentence-transformers（第三方服务与库） | 向量存储、本地向量化 | [[repos/infra/api-depend]]（待创建） |

> 说明：本仓无同工作区内的兄弟代码仓依赖，`depends-on` 字段按模板约定省略；跨边界细节在 `api-depend` 页展开。

## 相关流程
- 架构分层与目录路由见 [[repos/infra/architecture]]
- 候选流程清单见 [[repos/infra/candidate-flow]]（待创建，由 candidate-flows stage 生成）
- 主干流程与调用树见 [[repos/infra/flows/]]（待创建，由 deep-dive stage 生成）
