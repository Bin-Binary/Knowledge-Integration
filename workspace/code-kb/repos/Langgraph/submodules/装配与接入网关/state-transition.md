---
title: 装配与接入网关
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/main.py:start_server()
  - repos/Langgraph/app/application.py:AgentApplication.from_config_files()
  - repos/Langgraph/app/application.py:AgentApplication.bind_checkpointer()
  - repos/Langgraph/app/assembly/registry.py:ContainerAssemblyRegistry.run_all()
confidence: medium
status: active
---

# 状态迁移：装配与接入网关
> 组合根的不是业务状态机，而是**进程级生命周期状态机**：从模块导入到服务就绪、再到关停。

## 生命周期状态机
```mermaid
stateDiagram-v2
    [*] --> 已导入: import app/ api/（无持久化副作用）
    已导入 --> 配置已加载: main/bootstrap 读配置
    配置已加载 --> 装配中: from_config_files → run_all()
    装配中 --> 装配中: 阶段按 priority 10/20/30/35/40 依次填充 services
    装配中 --> 双图已编译: assemble_dual_graphs / build_master_agent_graph
    双图已编译 --> 检查点已绑定: bind_checkpointer(saver)
    检查点已绑定 --> 服务就绪: uvicorn 启动，lifespan 暴露路由
    服务就绪 --> 服务就绪: 单轮/流式请求（无状态批处理）
    服务就绪 --> 已关停: lifespan 退出，回收 GC 调度与连接
    已关停 --> [*]
```

## 迁移说明
| 当前状态 | 触发 | 目标状态 | 迁移动作 | 失败表现 | 置信度 |
|---|---|---|---|---|---|
| 已导入 | 进程启动 | 配置已加载 | 由 `main.py`/`bootstrap.py` 读取配置来源（文件/env） | 配置缺失即启动失败 | 高 |
| 配置已加载 | 调用 `AgentApplication.from_config_files(...)` | 装配中 | 构造 `AssemblyContext`（`sys_cfg`、`biz_cfg`、`services`） | 配置模型校验错误 | 高 |
| 装配中 | `ContainerAssemblyRegistry.run_all(ctx)` 逐阶段执行 | 双图已编译 | 五阶段依次装配后构建并编译双图 | **当前源码下 `_build_graph_middlewares` 形参/实参不匹配会抛 `TypeError`**（见 [[repos/Langgraph/submodules/装配与接入网关/constrains]]） | 高 |
| 双图已编译 | `bind_checkpointer(saver)` | 检查点已绑定 | 绑定外部检查点保存器（配合 `infra/checkpoint/deferred.py` 延迟绑定） | 未绑定即进入请求 → 状态不落库 | 高 |
| 检查点已绑定 | uvicorn 启动、lifespan 进入 | 服务就绪 | 注册路由（`/health`、`/v1/agent/chat`、`/v1/agent/chat/stream`、运维端点） | 端口占用/依赖不可用 | 高 |
| 服务就绪 | lifespan 退出 | 已关停 | 回收 GC 调度器、连接类资源 | 未回收即句柄泄漏 | 中 |

## 不变式
- **导入期副作用为零**：`import app/` 不产生持久化写入与连接建立（延迟绑定设计）。
- **装配单调不可重入**：`run_all` 只在启动期执行一次；运行期只读 `services`。
- **请求无会话内状态修改**：单轮/流式请求不改变生命周期状态，仅触发图执行。
- 依赖缺失时的降级（可选 MCP 依赖缺失）属子模块内部降级，不改变组合根状态。

## 外部依赖
- 状态推进依赖 [[repos/Langgraph/submodules/配置与预算治理/overview]] 的配置模型与 [[repos/Langgraph/submodules/运行时治理与持久化/overview]] 的检查点/GC 能力。
- 完整时序见 [[repos/Langgraph/flows/服务进程启动与双图装配/主干流程]]。
