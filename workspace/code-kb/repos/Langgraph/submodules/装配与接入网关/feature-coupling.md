---
title: 装配与接入网关
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/app/assembly/registry.py:ContainerAssemblyRegistry.register_stage()
  - repos/Langgraph/app/assembly/registry.py:ContainerAssemblyRegistry.run_all()
  - repos/Langgraph/app/assembly/registry.py:AssemblyContext
  - repos/Langgraph/app/container.py:_build_graph_middlewares()
  - repos/Langgraph/app/assembly/stages/01_core_infra.py:stages_01_core_infra()
confidence: high
status: active
---

# 特性耦合：装配与接入网关
> 组合根的耦合几乎全是**隐式的**：共享服务字典、装配时序、配置覆盖与协议约定——调用图看不出来，改错即静默或启动期崩溃。

## 耦合关系图
```mermaid
flowchart LR
    B([装配与接入网关])
    F1[基础设施适配层] -- 共享状态 services 字典 --> B
    F2[领域能力组件] -- 共享状态 services 字典 --> B
    B -- 时序 priority 10→40 --> F3[五阶段装配]
    B -- 配置 route_catalog 阈值覆盖 --> F4[配置与预算治理]
    B -- 协议级耦合 protocols/schemas --> F5[契约与协议层]
    B -- 事件/生命周期 lifespan --> F6[运行时治理与持久化]
    B -- 直接调用 编译双图 --> F7[图编排内核]
```
- **共享状态**：`04_agents_pool`/`05_planning_pipe` 都从 `ctx.services['agents']`/`['catalog']` 取值，键名是隐式契约。
- **时序**：`01_core_infra`(10) 必须先建 `adapters`，`05_planning_pipe`(40) 才可用预算解析器与代理注册表。
- **配置覆盖**：`01_core_infra` 内的 `_route_catalog(ctx)` 用 `sys_cfg.execution_budget.defaults.router_min_confidence_threshold` 覆盖路由目录阈值。
- **协议级耦合**：装配只依赖 `protocols/` 与 `schemas/`（如 `ToolRegistryProtocol`、`SkillCatalogProtocol`、`IntegrationManifest`、`TargetDomain`）。
- **生命周期**：`api/server.py:lifespan` 先 `bind_checkpointer` 再暴露服务，关闭时回收 GC 调度与连接。

## 耦合的特性
- **五阶段装配（自耦合，强时序）**：`core_infra(10) → knowledge_and_bus(20) → tools_and_integrations(30) → agents_and_pool(35) → planning_pipeline(40)`。顺序由 `priority` 决定，与文件编号无强制绑定——**改 priority 即改依赖方向**。
- **图中间件链（低置信度耦合点）**：`app/container.py:_build_graph_middlewares` 是中间件链的唯一装配点；仓库内两处调用传入 `memory_recall_top_k=...`，而该函数只声明 4 个形参 → 当前源码下会抛 `TypeError`（见 [[repos/Langgraph/constraints]]）。属"改装配点必须同步改调用方"的典型隐式耦合。
- **checkpointer 绑定时机**：`AgentApplication.bind_checkpointer(saver)` 与 `infra/checkpoint/deferred.py` 的延迟绑定机制配对使用，避免 import 期副作用；调用方（`api/server.py` lifespan）与门面必须保持"先绑定后对话"的时序约定。
- **配置与预算治理**：装配读 `system_config`/`business_config` 与预算卡；配置项更名会同时波及装配阶段与预算解析（跨子模块，见 [[repos/Langgraph/submodules/配置与预算治理/overview]]）。

## 耦合方式
- **共享状态（全局字典）**：`AssemblyContext.services` 为弱类型 `dict`，键名无静态校验；方向为单向（阶段写 → 应用读）。
- **时序（隐式）**：阶段按 priority 排序执行；`run_all` 前任何阶段不得自行调用 `run_all` 或提前取用未装配的键。
- **配置**：`sys_cfg`/`biz_cfg` 在装配期解析并覆盖部分组件默认值（路由阈值即例）；方向为配置 → 组件。
- **协议级耦合**：装配阶段与领域组件共用 `protocols/`、`schemas/` 定义；字段/枚举变更需双方同步。
- **事件**：lifespan 阶段的 GC 调度与遥测以"注册即运行"方式挂到进程生命周期，双向影响关闭顺序。

## 解耦边界与注意
- **牵连点**：新增一个装配阶段必须同时确认 `priority` 落点、`services` 键名唯一、下游阶段是否已就绪；删除或重命名 `services` 键会静默让下游取到 `None`。
- **同步检查**：修改 `_build_graph_middlewares` 签名，必须同步两处调用方；修改 `register_stage` 名字要同步日志与可观测性标签；修改配置项名要同步预算卡解析与 `route_catalog` 覆盖逻辑。
- **静默出错风险**：`dict` 取值的键拼写错误、`priority` 相同导致顺序不确定、`bind_checkpointer` 晚于首次调用导致状态未落库。
- 外部知识缺失：装配阶段是否允许跨阶段反向读取（依赖反转）无设计文档说明，此处按"只允许向后取用"推断（低置信度）。
