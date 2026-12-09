---
title: DeepAgent 中间件
type: overview
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - repos/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
  - repos/infra/deepagent/middlewares/__init__.py:_build_context_window()
  - repos/infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware
  - repos/infra/deepagent/subagents.py:build_worker_middlewares()
  - repos/infra/deepagent/subagents.py:prepare_subagents()
  - repos/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - repos/infra/deepagent/spec.py:DeepWorkerSpec
  - repos/infra/middlewares/deepagent_bridge.py
confidence: high
status: active
depends-on:
  - infra/DeepAgent 运行时
  - infra/异常映射引擎
  - infra/输入消毒管道
  - infra/可观测性
  - infra/受控执行后端
---

# infra / DeepAgent 中间件 子模块概览
> 本子模块是 `infra` 仓 DeepAgent 运行时的**运行期切面（洋葱中间件）包**：把"入参消毒与异常标准化、推理轮次遥测、上下文窗口治理与轮次预算熔断、虚拟路径归一化"四类横切关注点，从 `LangGraph` 图编译与业务插件中剥离出来，收拢为四个单一职责切面 + 一个声明式注册中心。
>
> 它对上游只暴露两个稳定入口——`DeepAgentMiddlewareRegistry.register()`（声明新切面）与 `build_pipeline()`（按序装配），因此新增横切能力**不需要改 `factory.py` / `runner.py` / `subagents.py`**（README §5 明确承诺）。
>
> 主智能体与每个内部子智能体共用同一套构建入口，只是传入不同的 `scoped_name` 与 `max_rounds`，从而保证"子智能体天然继承全部横切治理"。

## 模块定义

DeepAgent 中间件负责实现 `infra` 仓 DeepAgent 运行时（`infra/deepagent/`）中的**运行期横切治理**：以 `langchain.agents.middleware.AgentMiddleware` 的 `abefore_agent` / `awrap_model_call` / `awrap_tool_call` 三个钩子为挂载点，通过 `DeepAgentMiddlewareRegistry` 按 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 声明的顺序构建洋葱链，作用于 DeepAgent 主图与全部 `task` 派生子智能体。

## 子模块上下文

**所属仓/父模块**：本子模块在仓级「模块职责与组织」图中位于 `infra/deepagent/` 节点之下——父模块是 [[repos/infra/submodules/DeepAgent 运行时/overview]]（`spec.py` 配置规范、`factory.py` 图编译、`runner.py` 执行器、`subagents.py` 子智能体装配）。父模块负责"把图编译出来"，本子模块负责"图跑起来时每一轮怎么被治理"，两者以 `build_worker_middlewares()` 这一个函数为界。

**同仓兄弟子模块**：本子模块只持有编排逻辑，所有"被治理对象"的具体实现都在兄弟子模块里，因此它是典型的**下游编排者**（依赖别人，不被别人依赖，除兼容门面外）。

```mermaid
graph TD
    Parent["infra/deepagent 父模块<br/>spec.py / factory.py / runner.py / subagents.py"] -->|build_worker_middlewares 传入 ctx| Self["本子模块：DeepAgent 中间件<br/>注册中心 + 4 切面"]
    Self -->|asanitize 入口消息| San["输入消毒管道<br/>sanitization_pipeline.py"]
    Self -->|mapper 异常标准化| Map["异常映射引擎<br/>registry_exception_mapper.py"]
    Self -->|emit_component_status / get_current_trace_id| Obs["可观测性<br/>observability/"]
    Self -->|workspace_root 虚拟路径基准| Be["受控执行后端<br/>backends/（profile: ephemeral/workspace）"]
    Self -.->|不负责：模型容灾| Llm["高可用模型底座<br/>llm/ ResilientChatModel"]
```

> 兄弟子模块页尚未生成（本次仅产出本 topic 六件套）：上述链接为**边界占位双链**，由后续 `submodules` stage 补齐实体页后自动接通；本页所有对它们的职责描述均以源码 import/调用为证据。

关键上下文事实（代码验证，非推测）：

- 装配点在 `factory.build_worker()`：`build_worker_middlewares(scoped_name=spec.worker_name, spec=spec, effective_ws=effective_ws, sanitizer=sanitizer, exception_mapper=exception_mapper, max_rounds=55)`，结果整体作为 `create_deep_agent(middleware=...)` 入参。
- 子智能体装配点在 `subagents.prepare_subagents()`：按 `scoped_name=f"{spec.worker_name}/{sa_name}"`、`max_rounds=14` 重建一条独立链；子智能体可用配置字典的 `middleware_order` 覆盖默认顺序（局部精简切面）。
- `effective_ws` 由 `factory` 决定：仅当 `spec.backend_profile != "ephemeral"` 时为 `spec.workspace_root`，否则为 `None`——这一个值同时决定 `tool_sanitizer` 切面是否存在。

## 模块职责与组织

```mermaid
graph TD
    Reg["注册中心 registry.py<br/>DeepAgentMiddlewareRegistry + MiddlewareBuildContext<br/>DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER"]
    Init["包入口 __init__.py<br/>4 个 @register 构建器（导入即注册）"]

    Guard["切面1 guard / bridge.py<br/>入参消毒 + 异常标准化边界"]
    Tele["切面2 telemetry / telemetry.py<br/>轮次心跳 + 工具耗时遥测"]
    Window["切面3 context_window / context_window.py<br/>滑动折叠 + 两段式轮次预算 + 检查点门禁"]
    Tool["切面4 tool_sanitizer / tool_sanitizer.py<br/>虚拟路径归一化 + 无效参数剥离"]

    Facade["兼容门面 infra/middlewares/deepagent_*.py<br/>纯 re-export"]

    Init --> Reg
    Reg --> Guard & Tele & Window & Tool
    Facade -.->|re-export| Guard & Window & Tele & Tool
```

| 文件 | 职责单元 | 关键导出 |
|---|---|---|
| `registry.py` | 声明式注册中心与构建上下文 | `DeepAgentMiddlewareRegistry`、`MiddlewareBuildContext`、`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` |
| `__init__.py` | 内置切面登记（导入即注册） | 四个 `@register` 构建函数、`__all__` 汇总导出 |
| `bridge.py` | 切面 1：安全与异常边界 | `DeepAgentGuardMiddleware`、`DeepAgentExecutionError`、`map_deepagent_exception` |
| `telemetry.py` | 切面 2：可观测性遥测 | `DeepAgentTelemetryMiddleware` |
| `context_window.py` | 切面 3：上下文窗口与轮次预算 | `DeepAgentContextWindowMiddleware`、`compact_tool_messages` |
| `tool_sanitizer.py` | 切面 4：工具入参自动修复 | `DeepAgentToolSanitizerMiddleware`、`normalize_to_virtual_path` |
| `infra/middlewares/deepagent_*.py`（仓内另一目录） | 向后兼容门面（4 个文件合计 29 行） | 与上表同名符号的纯 `re-export` |

细节分别见 [[repos/infra/submodules/DeepAgent 中间件/api-both]]（接口面）、[[repos/infra/submodules/DeepAgent 中间件/feature-coupling]]（隐式耦合）、[[repos/infra/submodules/DeepAgent 中间件/state-transition]]（轮次预算状态机）、[[repos/infra/submodules/DeepAgent 中间件/constrains]]（约束与变更检查单）、[[repos/infra/submodules/DeepAgent 中间件/data-models]]（管理对象与字段）。

## 名词解释

- **切面 / 洋葱中间件（`AgentMiddleware`）**：`langchain.agents.middleware` 提供的横切插件基类，通过包裹式钩子介入图执行；注册名如 `"guard"` 与实现类解耦。
- **`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`**：内置管线默认顺序 `("guard", "telemetry", "context_window", "tool_sanitizer")`，列表顺序即装配顺序。
- **`MiddlewareBuildContext`**：`frozen=True` 的 dataclass，四个构建器唯一的信息来源（`scoped_name`/`spec`/`effective_ws`/`sanitizer`/`exception_mapper`/`max_rounds`）。
- **`scoped_name`**：切面的命名空间标识，主图为 `worker_name`，子智能体为 `worker_name/subagent_name`；遥测与异常 `failed_stage` 都用它。
- **硬熔断（hard stop）**：到达 `max_rounds` 最后一轮时物理剥离 `tools=[]`，强制模型直接交卷。
- **轨道一直写提醒 / 检查点门禁（nudge）**：在倒数第 2 轮注入"立即 `memory__store_note` + 落盘"提醒；在模型无 `tool_calls` 提前收尾时，用 `write_todos` 检查点完成度把模型拉回循环。
- **滑动折叠（compact）**：把中间历史中长度 > 500 字符的 `ToolMessage` 原地替换为 200 字符摘要，保留 `tool_call_id` 配对。
- **虚拟路径**：DeepAgents 原生文件工具使用的 `/xxx` 形式路径，必须以工作区根目录名为根（如 `/ds-build`），物理绝对路径会被静默归一化。

## 职责边界

**负责：**

- 切面的**注册、命名与装配顺序**：注册表、构建上下文、默认管线。
- 单轮**入口消息消毒**（仅最新一条 `HumanMessage`）与**异常标准化边界**（`GraphInterrupt`/`Interrupt` 放行，其余映射）。
- **推理轮次与工具调用遥测**：轮次心跳、工具入参摘要、耗时、结果预览、异常相位。
- **上下文窗口治理**：历史折叠、轮次预算（倒数第 2 轮提醒 + 末轮硬熔断）、检查点完成度门禁。
- **工具入参纠偏**：虚拟文件工具的路径归一化、`execute` 的 `timeout` 参数剥离、`UnicodeError` 降级为可操作提示。

**不负责：**

- 图编译、工具过滤、Skill 装载、`AGENTS.md` 契约注入（由 `DeepAgentRuntimeFactory` / `deepagent/subagents.py` 负责，置信度：高）。
- 模型级容灾（网关瞬态 400 重发、异构切备）（由 `ResilientChatModel` 在模型底座内完成，本包只做观测与异常兜底，置信度：高）。
- 异常语义映射规则本身（错误码/category/hint 的判定表）（由 `RegistryExceptionMapper` 负责，本子模块只调用，置信度：高）。
- 输入消毒的具体规则链（脱敏/JSON 修复）（由 `InputSanitizationPipeline` 负责，置信度：高）。
- 路径**权限**判定（是否允许访问）（由 `backends/permissions.py` 负责；本子模块只做路径**形状**归一化，置信度：高）。
- 日志字段脱敏（`Bearer`/`sk-*`/内网 IP）（由 `observability.ContextAndSanitizeFilter` 负责，置信度：高）。
- 前端/流式消费端如何渲染 `component_status` 事件（非本仓范围，置信度：中）。

**边界模糊点：**

- 异常"只映射一次"的责任被切成两段：`guard` 在钩子内映射，`runner.run()` 在顶层再兜一次 `map_deepagent_exception`；两处都以 `isinstance(exc, DeepAgentExecutionError)` 短路，实际生效点取决于异常是否被 LangGraph 包装（置信度：中，见 [[repos/infra/submodules/DeepAgent 中间件/constrains]]）。
- `infra/middlewares/` 目录名与 `infra/deepagent/middlewares/` 重名，前者已是纯门面，容易被误当作实现位置（README §2 目录图仍把中间件列在根级 `middlewares/` 下，置信度：高，属文档漂移）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| `infra/deepagent/spec.py` | `DeepWorkerSpec` 配置位（`enable_telemetry`、`enable_in_task_compaction`、`in_task_keep_recent`、`workspace_root`、`backend_profile`、`worker_name`）；`DEEPAGENTS_RESERVED_TOOL_NAMES` 决定哪些工具不在治理范围内 | [[repos/infra/submodules/DeepAgent 运行时/overview]] |
| `infra/sanitization_pipeline.py` | `InputSanitizationPipeline.asanitize()`：`guard` 的入口消息清洗；构造时若未注入则 `_sanitizer or InputSanitizationPipeline()` 兜底实例化 | [[repos/infra/api-depend]] |
| `infra/registry_exception_mapper.py` | `RegistryExceptionMapper.__call__(exc, trace_id=, failed_stage=, user_query=, extra_metadata=)` → `FailureContext` | [[repos/infra/api-depend]] |
| `infra/observability` | `emit_component_status(message, phase=)`（写 contextvar 中的流式队列）、`get_current_trace_id()` | [[repos/infra/submodules/可观测性/overview]] |
| `infra/backends`（间接） | `workspace_root` / `backend_profile` 决定 `effective_ws`，进而决定 `tool_sanitizer` 是否存在、虚拟根名取 `Path(workspace_root).name` | [[repos/infra/submodules/受控执行后端/overview]] |
| `schemas.recovery.FailureContext`（跨包） | `DeepAgentExecutionError` 的载荷结构（`trace_id`/`failed_stage`/`category`/`error_message`/`raw_output`/`metadata`） | [[repos/infra/api-depend]] |
| 第三方框架 `langchain.agents.middleware` / `langgraph` | `AgentMiddleware` 钩子契约、`ModelRequest.override()`、`ToolCallRequest.override()`、`ToolMessage` 配对语义 | 非本仓代码，无知识库页 |

## 相关流程

暂无已深挖的流程页（`candidate-flow` / `deep-dive` stage 未执行）。以本子模块为核心的候选流程，供后续深挖登记：

- **单次 `run()` 内的推理-工具循环治理**（`runner.run` → 图 `ainvoke` → 四切面钩子 → `AgentResponse` 轨迹提取）。
- **异常从工具/模型冒泡到 `DeepAgentExecutionError` 的标准化链路**（`awrap_tool_call` → `map_deepagent_exception` → `runner` 顶层兜底）。
- **轮次预算触顶交卷**（`context_window` 硬熔断 → `tools=[]` → 强制结论）。
