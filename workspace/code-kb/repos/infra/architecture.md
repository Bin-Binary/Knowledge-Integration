---
title: infra 逻辑架构与路由链
type: architecture
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/README.md
  - sources/infra/__init__.py
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
confidence: medium
status: active
---

# infra 仓库逻辑视图
> infra 是 Python 库形态的 DeepAgents 运行时装配仓：对外暴露「工厂 + 运行器 + 工具注册」门面，向内把模型适配、后端沙箱、中间件治理、技能/MCP 扩展缝合成可执行 worker。无 main/CLI/服务进程入口。

## 分层逻辑视图

| 层 | 成员 | 职责 | 允许依赖方向 |
|---|---|---|---|
| L1 包门面层 | `__init__.py`、`deepagent_runtime.py` | 统一公共 API、注入 `PYTHONUTF8=1`、向后兼容重导出垫片 | 仅向下 |
| L2 能力域子包 | `deepagent/`、`backends/`、`middlewares/`、`tools/`、`skills/`、`mcp/`、`vector/` | 装配、执行、受控 IO、扩展接入 | 向下 + 同层仅经门面 |
| L3 横切基础设施 | `adapters.py`、`exceptions.py`、`registry_exception_mapper.py`、`default_exception_specs.py`、`observability.py`、`sanitization_pipeline.py`、`quality_evaluator.py` | 模型适配、异常标准化、可观测、清洗、评估 | 被 L2 依赖，不反向 |

## 架构图

```mermaid
flowchart TD
    Consumer["调用方应用"] --> Facade["L1 门面: __init__.py / deepagent_runtime.py"]
    Facade --> Factory["deepagent/factory.py: DeepAgentRuntimeFactory.build_worker()"]
    Facade --> Runner["deepagent/runner.py: DeepAgentWorkerRunner.run()"]
    Factory --> Spec["deepagent/spec.py: DeepWorkerSpec / ResilientChatModel"]
    Factory --> BackendFac["backends/factory.py: BackendFactory.create()"]
    Factory --> ToolReg["tools/registry.py: AggregatedToolRegistry.build_from_catalog()"]
    Factory --> Skills["skills/catalog_loader.py + skill_loader.py"]
    Factory --> MW["middlewares/* 洋葱链"]
    BackendFac --> FsBackend["backends/filesystem.py + encoding_fallback.py"]
    BackendFac --> Sandbox["backends/sandbox.py + permissions.py: WorkspacePathGuard"]
    ToolReg --> GitTools["tools/git_tools.py 受控 Git 工具"]
    ToolReg --> Mcp["mcp/client_manager.py + tool_provider.py"]
    MW --> Adapt["adapters.py 模型适配"]
    MW --> Obs["observability.py 可观测"]
    MW --> Exc["exceptions.py + registry_exception_mapper.py"]
    Runner -->|"create_deep_agent()"| DeepAgents["第三方: deepagents / langgraph"]
    Adapt --> LLM["第三方: langchain 模型 / 供应商 API"]
    Skills --> Vec["vector/local_embedder.py + qdrant_store.py"]
```

## 组件职责与路由

| 组件 | 逻辑视图定位 | 详细页 |
|---|---|---|
| 包门面与公共 API | 唯一对外 import 面、编码环境注入 | [[repos/infra/overview]] |
| 运行时配置与规范 | frozen spec 描述 worker 全部可配项 | [[repos/infra/submodules/运行时配置规范/overview]] |
| 子智能体装配与中间件链 | AGENTS.md 占位符渲染 + 中间件洋葱序 | [[repos/infra/submodules/子智能体装配与中间件链/overview]] |
| 运行时工厂与执行器 | 编译期装配 + 运行期轮次驱动 | [[repos/infra/submodules/运行时工厂与执行器/overview]] |
| 受控文件系统后端 | 路径归一 + 非 UTF-8 降级 | [[repos/infra/submodules/受控文件系统后端/overview]] |
| 本地沙箱与权限守卫 | 工作区边界三重校验 + shell 熔断 | [[repos/infra/submodules/本地沙箱与权限守卫/overview]] |
| 横切治理中间件 | 上下文窗、遥测、工具入参清洗 | [[repos/infra/submodules/横切治理中间件/overview]] |

## 关键设计决策

1. **库门面而非服务**：所有能力经 `__init__.py` 导出，宿主应用负责生命周期与并发，仓内不持有进程级全局状态（低置信度：仅据门面与工厂签名推断）。
2. **配置不可变**：`DeepWorkerSpec` 为 frozen，编译期一次性定型，运行期不接受配置热改，避免脏读共享状态。
3. **后端三模式可插拔**：`BackendFactory.create()` 按 spec 决定受控文件系统 / 受控本地沙箱 / 纯内存模式，权限校验统一收口到 `WorkspacePathGuard`。
4. **失败以结构化错误回灌模型**：后端异常不直接抛穿，而是转成可读错误文本回灌 LLM，配合异常映射器在外层收敛为 `DeepAgentExecutionError`。
5. **工具自发现 + 保留名过滤**：`@register_provider` 递归扫描 + `inspect.signature` 依赖注入，装配期剔除与内建保留名冲突的工具。

## 路由链

- 仓级总览：[[repos/infra/overview]]
- 子模块六件套：见上表 `详细页` 列（`type: overview` 为主锚，承载 `depends-on`）
- 边界与契约：[[repos/infra/api-surface]]、[[repos/infra/api-depend]]、[[repos/infra/constraints]]、[[repos/infra/data-models]]
- 运行视图：[[repos/infra/candidate-flow]]（候选流程清单，runtime 视图入口）
- 术语：[[repos/infra/glossary]]

## 待回写（confidence: medium 的成因）

- `middlewares/` 各中间件在洋葱链中的**精确顺序**未逐行核对，归 [[repos/infra/submodules/子智能体装配与中间件链/overview]] 补充。
- `BackendFactory.create()` 三模式的**具体判据与默认值**待 [[repos/infra/submodules/本地沙箱与权限守卫/overview]] 回写。
- `default_exception_specs.py` 的异常规格**完整条目**待 supplements stage 的 [[repos/infra/constraints]] 回写。
