---
title: DeepAgent 中间件
type: data-models
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - repos/infra/deepagent/middlewares/registry.py:MiddlewareBuildContext
  - repos/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry._BUILDERS
  - repos/infra/deepagent/middlewares/bridge.py:DeepAgentExecutionError
  - repos/infra/deepagent/middlewares/context_window.py:compact_tool_messages()
  - repos/infra/deepagent/middlewares/tool_sanitizer.py:DeepAgentToolSanitizerMiddleware._sanitize_tool_request()
  - repos/infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()
confidence: high
status: active
---

# infra 数据模型

> **适用面**：`infra` 仓子模块「DeepAgent 中间件」。本页只收本子模块**自有**的管理对象与结构；被治理的外部结构（`AgentState`、`ModelRequest`、`ToolCallRequest`、`BaseMessage` 家族）标注归属并说明本模块如何使用它们，完整定义不在此复刻。

## 管理对象

### 管理对象说明

管理对象按"本子模块真正持有/改造的那一份数据"划分，而不是按类个数划分：注册表与构建上下文属于**装配期**数据；异常载体、消息轨迹、工具调用请求、检查点清单属于**运行期**被四个切面读写的数据。划分视角取"切面一侧"（谁改谁负责），若换"框架一侧"视角（按 LangGraph 状态分类）可得到另一组聚合，本页取前者（低置信度：划分无唯一解，此处依代码写入点聚合）。

### 管理对象

| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| **切面注册表**（`DeepAgentMiddlewareRegistry._BUILDERS`） | 进程级 `Dict[str, MiddlewareBuilder]`，把管线名映射到构建函数；是"名字序列 → 实例列表"的唯一解析表 | 已注册名字集合（仅在抛 `KeyError` 的消息里被打印）；无公开读取接口 | `register(name)` 写入/覆盖；`build_pipeline(ctx, order)` 读取并按序实例化 |
| **切面构建上下文**（`MiddlewareBuildContext`） | `frozen=True` dataclass，装配期一次性传入六个字段，四个构建器都只读它 | `scoped_name`、`spec`、`effective_ws`、`sanitizer`、`exception_mapper`、`max_rounds` | 只有构造（不可变）；要"改"只能新建实例 |
| **标准化执行异常**（`DeepAgentExecutionError` ← `FailureContext`） | 运行期异常的唯一跨层载体；把任意异常转成带 `error_code`/`user_friendly_hint` 的业务异常 | `failure_context`、`message`、`error_code`、`raw_output`、`user_friendly_hint`、`metadata` | 构造（须传 `FailureContext`）；`str()` 取 `error_message`；可 `raise ... from exc` |
| **消息轨迹窗口**（`Sequence[BaseMessage]` → 三区：head / middle / tail） | `context_window` 每轮读入并派生出的折叠结果；head 永久保真到首条 `HumanMessage`，tail 保真最近 `keep_recent` 条，middle 中 >500 字符的 `ToolMessage` 被替换为摘要 | 每条消息的 `type`、`content`、`tool_call_id`、`name`、`tool_calls`、`response_metadata.finish_reason`；分区的条数与边界下标 | `compact_tool_messages()` 派生新列表；`_extract_latest_todos()` 只读扫描；`_extract_last_ai_message()` 取响应末条 `AIMessage` |
| **工具调用请求**（`ToolCallRequest` → `tool_call: {name, args, id}`） | `tool_sanitizer` 就地派生修正后的请求；只改 `args` 中的路径与 `timeout`，`name`/`id` 原样保留 | `tool_call["name"]`、`tool_call["args"]`（键敏感：`path`/`file_path`/`timeout`）、`tool_call["id"]`（配对键） | `override(tool_call={...})` 派生；`_sanitize_tool_request()` 判定 `changed` 决定是否派生 |
| **检查点清单**（`write_todos` 的 `todos: List[Dict]`） | 模型自建的多步计划快照，`context_window` 用它做"能否交卷"的确定性门禁 | 每项的 `status`（`completed` 才算完成）、`content`（展示用）、其它未消费字段 | 只读提取（`_extract_latest_todos`），不写回；仅用于生成 nudge 文案 |

### 管理对象关系图

```mermaid
classDiagram
    direction LR

    class DeepAgentMiddlewareRegistry {
        <<class-level>>
        +Dict~str,MiddlewareBuilder~ _BUILDERS
        +register(name) MiddlewareBuilder
        +build_pipeline(ctx, order) List~AgentMiddleware~
    }

    class MiddlewareBuildContext {
        <<frozen dataclass>>
        +str scoped_name
        +DeepWorkerSpec spec
        +Optional~str~ effective_ws
        +Optional~InputSanitizationPipeline~ sanitizer
        +Optional~RegistryExceptionMapper~ exception_mapper
        +Optional~int~ max_rounds
    }

    class MiddlewareBuilder {
        <<type alias>>
        Callable(ctx) Optional~AgentMiddleware~
    }

    class DeepAgentExecutionError {
        +FailureContext failure_context
        +str error_code
        +str user_friendly_hint
        +dict metadata
    }

    class FailureContext {
        <<schemas.recovery 外部>>
        +str trace_id
        +str failed_stage
        +str category
        +str error_message
        +str raw_output
        +dict metadata
    }

    class MessageWindow {
        <<派生视图>>
        +list head
        +list middle
        +list tail
    }

    class BaseMessage {
        <<langchain_core 外部>>
    }

    class ToolCallRequest {
        <<langgraph 外部>>
        +dict tool_call
        +override()
    }

    class TodoCheckpoint {
        +list~dict~ todos
    }

    DeepAgentMiddlewareRegistry "1" o-- "*" MiddlewareBuilder : 登记
    DeepAgentMiddlewareRegistry ..> MiddlewareBuildContext : build_pipeline 消费
    MiddlewareBuilder ..> MiddlewareBuildContext : 入参
    DeepAgentExecutionError *-- FailureContext : 组合不可变载荷
    MessageWindow *-- BaseMessage : 引用元素
    MessageWindow ..> TodoCheckpoint : 只读提取
    ToolCallRequest ..> MessageWindow : 归一化后进入工具执行
```

### 关键字段契约

**`MiddlewareBuildContext`（装配期唯一信息源）**

| 字段 | 类型 | 语义 | 谁写 | 谁读 |
|---|---|---|---|---|
| `scoped_name` | `str` | 命名空间：主图 `worker_name`，子图 `"{worker}/{subagent}"`；同时用作 `failed_stage` 与遥测前缀 | `build_worker_middlewares` | `guard`/`telemetry`/`context_window` |
| `spec` | `DeepWorkerSpec`（frozen） | 配置位来源：`enable_telemetry`、`enable_in_task_compaction`、`in_task_keep_recent`、`worker_name` | `factory.build_worker` | 四个构建器 |
| `effective_ws` | `Optional[str]` | 非 `ephemeral` 后端下的物理工作区根；**为 `None` 时 `tool_sanitizer` 不构建** | `factory.build_worker` | `_build_tool_sanitizer` |
| `sanitizer` | `Optional[InputSanitizationPipeline]` | 入口消毒管道；`None` 时 `guard` 自建默认实例 | `runner`/`factory` 透传 | `_build_guard` |
| `exception_mapper` | `Optional[RegistryExceptionMapper]` | 异常映射器；`None` 时 `guard` 不映射、原样抛出 | `runner`/`factory` 透传 | `_build_guard` |
| `max_rounds` | `Optional[int]` | 轮次预算：主图 55、子图 14；`None` 则 `context_window` 只折叠不熔断 | 调用点写死 | `_build_context_window` |

**`FailureContext`（跨包结构，本模块只消费）**

| 字段 | 本模块用法 | 落到哪 |
|---|---|---|
| `category` | 直接当 `error_code` | `AgentBusinessError.error_code` |
| `error_message` | 当异常 `message`；已由映射器截断脱敏 | `str(exc)` |
| `raw_output` | 原样透传 | `AgentBusinessError.raw_output` |
| `metadata["user_friendly_hint"]` | **字符串键取值**，缺失则为 `None` | `AgentBusinessError.user_friendly_hint` |
| `metadata` | `dict()` 浅拷贝后整体透传（含 `tool_name` 等由切面注入的 `extra_metadata`） | `AgentBusinessError.metadata` |
| `trace_id` | 由 `get_current_trace_id()` 填入（contextvar），本模块不解析 | 供链路检索 |
| `failed_stage` | 填 `worker_name`/`scoped_name`（主/子可区分） | 供归因 |

**消息窗口三区不变式**（`compact_tool_messages` 的隐含契约）

| 不变式 | 含义 | 违反后果 |
|---|---|---|
| `len(messages) <= keep_recent + 2` 即原样返回 | 短会话零成本 | 否则每轮无谓重建请求 |
| `head` 末尾必为首条 `HumanMessage`（含），此前元素（如 `SystemMessage`）永久保真 | 初始任务指令不被挤掉 | 模型失去任务目标 |
| `tail` = 最后 `keep_recent` 条，逐条保真不做任何改写 | 近期上下文完整 | 模型"忘记上一步" |
| `middle` 中被折叠的 `ToolMessage` 必须沿用原 `tool_call_id` 与 `name` | 消息配对不变 | LangGraph 配对失败 |
| `middle` 中非 `ToolMessage` 或 ≤500 字符的元素原样保留 | 只治理噪声 | 折叠行动记录 → 丢证据 |

**检查点清单字段**：只消费 `todos[].status`（`== "completed"` 才算完成）与 `todos[].content`（nudge 文案展示，最多 5 条）；`args["todos"]` 优先从最近一条 `AIMessage.tool_calls` 中名为 `write_todos` 的调用入参读取，取不到再解析同名 `ToolMessage` 的 JSON 载荷（支持 `{"todos": [...]}` 与裸数组两种形状）。

> 完整的状态迁移语义见 [[repos/infra/submodules/DeepAgent 中间件/state-transition]]；字段级约束与量化规格见 [[repos/infra/submodules/DeepAgent 中间件/constrains]]。
