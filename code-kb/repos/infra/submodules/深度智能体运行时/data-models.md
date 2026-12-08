---
title: 深度智能体运行时
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/middlewares/registry.py:MiddlewareBuildContext
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner
  - sources/infra/deepagent/subagents.py:prepare_subagents()
  - sources/infra/deepagent/spec.py:extract_chat_models()
confidence: high
status: active
---

# infra 数据模型
> 本子模块的核心管理对象是「工作节点规格」「中间件构建上下文」「工作节点执行器」三类；其余为 LangGraph/协议层经手对象（RouteContext、AgentResponse、AgentStep）与装配期临时字典。

## 管理对象

### 管理对象说明
按「装配契约 → 构建参数 → 运行载体」的业务视角聚合：`DeepWorkerSpec` 是唯一输入契约；`MiddlewareBuildContext` 是把规格投影为中间件的一层冻结视图；`DeepAgentWorkerRunner` 是携带图实例缓存的运行载体；`DeepAgentMiddlewareRegistry` 是进程级扩展注册表。该划分基于类职责与生命周期一致性推断（低置信度，架构文档未提供）。

### 管理对象
| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| DeepWorkerSpec | 单体工作节点不可变配置规范（`frozen=True, arbitrary_types_allowed=True`） | `worker_name`；`system_prompt`；`backend_profile`（默认 `"ephemeral"`）；`workspace_root`；`allowed_roots`；`extra_path_rules`（`PathAccessRule` 元组）；`enable_shell`（默认 False）；`shell_timeout_sec`（60.0）；`skills_dirs`；`internal_subagents`（字典元组）；`local_interrupt_on`；`enable_telemetry`（True）；`recursion_limit`（80）；`enable_in_task_compaction`（True）；`in_task_keep_recent`（12） | Pydantic 校验与序列化；不允许字段赋值（冻结） |
| MiddlewareBuildContext | 中间件构建的不可变投影（`@dataclass(frozen=True)`） | `scoped_name`（`worker` 或 `worker/subagent`）；`spec`；`effective_ws`（ephemeral 时为 None）；`sanitizer`；`exception_mapper`；`max_rounds`（主图 55 / 子图 8） | 仅供 `MiddlewareBuilder` 读取 |
| DeepAgentMiddlewareRegistry | 链位名 → 构建器的进程级注册表（类属性 `_BUILDERS`） | 已注册链位名集合（默认 `guard/telemetry/context_window/tool_sanitizer`） | `register(name)` 注册；`build_pipeline(ctx, order)` 按序装配，缺失抛 `KeyError`，builder 返回 None 则跳过 |
| DeepAgentWorkerRunner | 面向 AgentPlugin 的执行器，持有懒编译图缓存 | `_spec`；`_primary_model`/`_backup_model`；`_tool_registry`/`_skill_catalog`；`_exception_mapper`/`_sanitizer`；`_checkpointer`；`_extra_tools`；`_compiled_graph`（初始 None） | `ensure_compiled()` 懒编译并缓存；`run(context, extra_system_blocks, thread_id)` 执行并规约结果 |
| 子智能体描述字典 | `internal_subagents` 元素及其装配后形态（普通 dict，非模型） | `name`；`description`；`system_prompt`（追加 AGENTS.md 契约后缀）；`tools`；`model`（归一化为 ResilientChatModel）；`middleware`/`middleware_order` | 由 `prepare_subagents` 逐项拷贝、注入、解析工具名 |
| 模型二元组 | `extract_chat_models` 的产物 | `primary`（BaseChatModel/ResilientChatModel）；`backup`（可 None） | 透传或按 `_primary`/`_inner` 最多 5 层剥离 |

### 管理对象关系图
```mermaid
classDiagram
    class DeepWorkerSpec {
        +worker_name
        +backend_profile
        +recursion_limit=80
        +internal_subagents
    }
    class MiddlewareBuildContext {
        +scoped_name
        +effective_ws
        +max_rounds
    }
    class DeepAgentMiddlewareRegistry {
        +register(name)
        +build_pipeline(ctx, order)
    }
    class DeepAgentWorkerRunner {
        +ensure_compiled()
        +run(context)
    }
    class 子智能体描述字典 {
        +name
        +tools
        +middleware
    }
    DeepAgentWorkerRunner --> DeepWorkerSpec : 持有 frozen 实例
    %% DeepAgentWorkerRunner 委托 DeepAgentRuntimeFactory.build_worker()
    MiddlewareBuildContext --> DeepWorkerSpec : 引用
    DeepAgentMiddlewareRegistry --> MiddlewareBuildContext : 消费
    DeepWorkerSpec --> 子智能体描述字典 : internal_subagents 展开
    子智能体描述字典 --> MiddlewareBuildContext : 每项独立 scoped_name/max_rounds=8
```

> 附注：`DeepAgentRuntimeFactory` 为无状态静态工厂，不构成管理对象；`RouteContext`/`AgentResponse`/`AgentStep` 归协议层，见 [[repos/infra/data-models]]；装配与执行链见 [[repos/infra/flows/Worker装配与执行链/主干流程]]。
