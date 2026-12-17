---
title: 装配与接入网关
type: overview
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
confidence: high
status: active
depends-on:
  - Langgraph/图编排内核
  - Langgraph/图中间件管线
  - Langgraph/契约与协议层
  - Langgraph/配置与预算治理
  - Langgraph/基础设施适配层
  - Langgraph/运行时治理与持久化
  - Langgraph/领域能力组件
---

# Langgraph / 装配与接入网关 子模块概览
> 本子模块是整仓的**唯一组合根（composition root）与对外接入面**：对外暴露 HTTP/SSE 接口，对内按五阶段 DI 把所有子模块装配成两张可执行图。
> 全仓只有这里 `new` 具体实现、只有这里 `import` 全部其余 7 组子模块；其它子模块一律面向 `protocols/` 协议编程。
> 入口链：`main.py → bootstrap → AgentApplication.from_config_files → assemble_dual_graphs → ContainerAssemblyRegistry.run_all → build_master_agent_graph`。

## 模块定义
装配与接入网关负责实现 Langgraph 仓中「**进程启动 → 容器装配 → 图构建 → HTTP/SSE 接入**」这一段，使所有领域能力与基础设施适配器在运行期以依赖注入方式被组合成可服务的 Agent 运行时。

## 子模块上下文
```mermaid
graph TD
    Self["本子模块: 装配与接入网关"]
    Self -->|注入 services| 内核["兄弟子模块: 图编排内核"]
    Self -->|构造中间件链| 中间件["兄弟子模块: 图中间件管线"]
    Self -->|实现/校验契约| 契约["兄弟子模块: 契约与协议层"]
    Self -->|读配置与预算卡| 配置["兄弟子模块: 配置与预算治理"]
    Self -->|装配适配器| 基础设施["兄弟子模块: 基础设施适配层"]
    Self -->|绑定 checkpointer 与 GC| 治理["兄弟子模块: 运行时治理与持久化"]
    Self -->|注册代理与规划器| 领域["兄弟子模块: 领域能力组件"]
```
- 在仓级 [[repos/Langgraph/overview]] 的「模块职责与组织」图中，本组对应 `app/`（`AgentApplication` + `container.py` + `assembly/`）与 `api/` 两个节点。
- 与兄弟子模块的关系为**单向装配**：本组依赖其余 7 组，7 组不反向依赖本组（依赖方向与组合根一致，见 [[repos/Langgraph/architecture]]）。

## 模块职责与组织
```mermaid
graph TD
    MAIN["main.py: 进程入口"] --> BOOT["bootstrap.py: 运行期引导与目录准备"]
    MAIN --> SRV["api/server.py: FastAPI 应用与 lifespan"]
    BOOT --> APP["app/application.py: AgentApplication 门面"]
    SRV --> APP
    APP --> ASSM["app/assembly/registry.py: ContainerAssemblyRegistry.run_all"]
    ASSM --> S1["core_infra (priority=10)"]
    ASSM --> S2["knowledge_and_bus (priority=20)"]
    ASSM --> S3["tools_and_integrations (priority=30)"]
    ASSM --> S4["agents_and_pool (priority=35)"]
    ASSM --> S5["planning_pipeline (priority=40)"]
    APP --> GRAPHS["双图构建: 主控状态图 + 规划/子代理图"]
    APP --> MW["app/container.py: 中间件链与容器字段装配"]
    SRV --> OPS["api/ops_router.py: 可观测性运维路由"]
```
五阶段装配以 `@ContainerAssemblyRegistry.register_stage(name, priority)` 声明，按 priority 升序执行，共享同一 `AssemblyContext`（`.sys_cfg` / `.biz_cfg` / `.services`）；每阶段把自建对象写入 `ctx.services`，后续阶段与 `AgentApplication` 只按 key 取用。

## 名词解释
- **组合根（composition root）**：唯一允许 `new` 具体实现并决定对象生命周期的位置；本仓即 `app/` 装配段。
- **装配阶段（assembly stage）**：以 `register_stage` 注册的具名装配函数，带 `priority` 排序，签名为 `(ctx: AssemblyContext) -> None`。
- **AssemblyContext**：阶段间共享上下文，携带系统配置 `sys_cfg`、业务配置 `biz_cfg` 与已装配对象字典 `services`。
- **AgentApplication**：对外门面，持有已编译图与容器，向 `api/` 暴露对话与会话能力。
- **接入网关**：`api/server.py` 的 HTTP/SSE 层与 `api/ops_router.py` 的运维接口合称，不承载业务逻辑。
- 其余术语见 [[repos/Langgraph/glossary]]。

## 职责边界
**负责：**
- 进程启动、生命周期钩子、配置加载与目录准备。
- 五阶段依赖注入装配、服务字典填充、双图构建与中间件链组装。
- HTTP/SSE 路由定义、请求模型校验、流式事件转发、运维端点挂载。

**不负责：**
- 图内节点语义与条件边判定（由 [[repos/Langgraph/submodules/图编排内核/overview]] 负责，置信度：高）。
- 领域决策、意图识别、路由与恢复策略（由 [[repos/Langgraph/submodules/领域能力组件/overview]] 负责，置信度：高）。
- 适配器内部的模型调用与工具聚合（由 [[repos/Langgraph/submodules/基础设施适配层/overview]] 负责，置信度：高）。
- 预算卡数值与回退链（由 [[repos/Langgraph/submodules/配置与预算治理/overview]] 负责，置信度：高）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `langgraph` / `langchain_core` | StateGraph 编译、消息类型 | [[repos/Langgraph/api-depend]] |
| `fastapi`（APIRouter / StreamingResponse / CORS） | 接入网关的 HTTP 与 SSE | [[repos/Langgraph/api-surface]] |
| `protocols/` 协议 | 装配期按协议注入，避免耦合具体实现 | [[repos/Langgraph/submodules/契约与协议层/overview]] |
| 运行期数据目录（检查点 SQLite、user_memory、向量库） | 启动期准备与绑定 | [[repos/Langgraph/api-depend]] |
| 环境变量 / 配置文件（system·business·pipeline·route_catalog 等） | 装配参数来源 | [[repos/Langgraph/submodules/配置与预算治理/overview]] |

## 相关流程
- [[repos/Langgraph/flows/服务进程启动与双图装配/主干流程]]
- [[repos/Langgraph/flows/主控状态图4+1拓扑与非流式单轮问答/主干流程]]
- [[repos/Langgraph/flows/SSE流式问答与事件泵/主干流程]]
- [[repos/Langgraph/flows/图级洋葱中间件管线/主干流程]]
- [[repos/Langgraph/flows/运行期数据治理与遥测/主干流程]]

配套成员页：[[repos/Langgraph/submodules/装配与接入网关/api-both]]、[[repos/Langgraph/submodules/装配与接入网关/feature-coupling]]、[[repos/Langgraph/submodules/装配与接入网关/state-transition]]、[[repos/Langgraph/submodules/装配与接入网关/constrains]]、[[repos/Langgraph/submodules/装配与接入网关/data-models]]。
