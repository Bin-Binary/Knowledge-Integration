---
title: 运行时工厂与执行器
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
confidence: medium
status: active
depends-on:
  - infra/运行时配置规范
  - infra/子智能体装配与中间件链
  - infra/本地沙箱与权限守卫
  - infra/受控文件系统后端
---

# infra / 运行时工厂与执行器 子模块概览
> `infra` 的执行核心：工厂把 spec 编译成可执行 agent 图（一次性装配），运行器按 `(route_context, thread_id)` 懒加载编译并缓存图，驱动 LLM 轮次、工具调用与结果收敛。

## 模块定义

运行时工厂与执行器负责实现 `infra` 中「编译期装配 + 运行期驱动」两大职责：`DeepAgentRuntimeFactory.build_worker()` 依据 spec 创建后端、聚合工具、渲染提示词并套中间件链后产出 worker；`DeepAgentWorkerRunner.run()` 在首次调用时懒加载编译图并缓存，随后驱动消息清洗、模型轮次、工具调用与响应封装。

## 子模块上下文

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 运行时工厂与执行器"]
    Spec["运行时配置规范"] -->|配置| Self
    Sub["子智能体装配与中间件链"] -->|图实参| Self
    Backend["受控文件系统后端 / 本地沙箱与权限守卫"] -->|工具后端| Self
    Self -->|执行结果| Host["宿主应用"]
    Self -->|异常| Exc["统一异常与声明式映射"]
```

- 所属仓：[[repos/infra/overview]]（`deepagent/` 能力域主执行节点）。
- 仓库级逻辑视图：[[repos/infra/architecture]]。
- 仓内唯一持有**执行态**的子模块，其余均为无状态能力单元。

## 模块职责与组织

```mermaid
graph TD
    BF["装配单元: DeepAgentRuntimeFactory.build_worker()"] --> BK["后端选择: BackendFactory.create()"]
    BF --> TG["工具聚合: AggregatedToolRegistry.build_from_catalog()"]
    BF --> AS["agent 构造: 子智能体装配 + 中间件链"]
    BF --> CA["编译单元: create_deep_agent()"]
    RN["执行单元: DeepAgentWorkerRunner.run()"] --> LC["懒加载编译图 + thread_id 缓存"]
    RN --> MS["消息清洗与 trace/session 绑定"]
    RN --> LT["LLM 轮次: 滑窗折叠 + 伪终止续推"]
    RN --> TC["工具调用与结果回灌"]
    LT --> Out["AgentStep / AgentResponse 收敛"]
    TC --> Out
```

## 名词解释

- **worker**：工厂产出的可执行装配体（图 + 后端 + 工具 + 中间件）。
- **懒加载编译**：图不在构造时编译，而在首次 `run()` 时编译并按 `thread_id` 缓存。
- **伪终止续推**：模型给出"看似结束"的输出但任务未完成时，运行器继续推进轮次。
- **滑窗折叠**：历史消息超窗时折叠早期内容以保持上下文可控。
- **GraphInterrupt 严格透传**：图级中断异常不得被吞并或转换，须原样上抛。

## 职责边界

**负责：**
- 编译期：后端创建、工具聚合、agent 构造、图编译。
- 运行期：懒加载缓存、消息清洗、轮次驱动、工具调用编排、结果封装、中断透传。

**不负责：**
- 中间件内部治理逻辑（归 [[repos/infra/submodules/横切治理中间件/overview]]，置信度:高）。
- 后端路径与权限校验细节（归 [[repos/infra/submodules/本地沙箱与权限守卫/overview]]，置信度:高）。
- 异常规格定义与映射表（归第 3 组「统一异常与声明式映射」，置信度:中）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| 第三方 `deepagents` / `langgraph` | agent 图构造、中断机制、执行循环 | [[repos/infra/api-depend]] |
| 第三方 `langchain-core` | 消息、工具、模型调用协议 | [[repos/infra/api-depend]] |

## 相关流程

- 候选流程「Worker 编译装配流」「请求执行流」「模型容灾与异常标准化流」：见 [[repos/infra/candidate-flow]]。
