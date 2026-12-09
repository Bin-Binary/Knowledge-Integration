---
title: DeepAgent 中间件
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - repos/infra/deepagent/middlewares/__init__.py:_build_context_window()
  - repos/infra/deepagent/middlewares/__init__.py:_build_tool_sanitizer()
  - repos/infra/deepagent/middlewares/context_window.py:DeepAgentContextWindowMiddleware.awrap_model_call()
  - repos/infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware.abefore_agent()
  - repos/infra/deepagent/middlewares/telemetry.py:DeepAgentTelemetryMiddleware.awrap_tool_call()
  - repos/infra/deepagent/middlewares/tool_sanitizer.py:_VIRTUAL_FS_TOOLS
  - repos/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - repos/infra/deepagent/subagents.py:prepare_subagents()
  - repos/infra/deepagent/runner.py:DeepAgentWorkerRunner._build_input_messages()
  - repos/infra/observability/legacy_context.py:emit_component_status()
confidence: medium
status: active
---

# 特性耦合：DeepAgent 中间件
> 本子模块的耦合绝大部分**不在调用图里**：它以"配置位决定是否存在""工具名字面量当协议""框架钩子签名当契约""实例状态跨请求复用"四种方式与父模块、兄弟子模块和第三方框架隐性绑定。改本子模块最常踩的不是编译错误，而是**静默失效**——切面还在、管线没崩，但治理不再生效。
>
> 父模块与兄弟子模块的依赖方向见 [[repos/infra/submodules/DeepAgent 中间件/overview]]；轮次预算相位状态机见 [[repos/infra/submodules/DeepAgent 中间件/state-transition]]。

## 耦合关系图

```mermaid
flowchart LR
    B([本子模块<br/>DeepAgent 中间件])

    Spec["DeepAgent 运行时<br/>DeepWorkerSpec 配置位 / max_rounds 调用点"] -- 配置决定切面存在性(控制耦合) --> B
    Runner["DeepAgent 运行时<br/>runner._build_input_messages 拼接式 HumanMessage"] -- 消毒对象形状 --> B
    B -- 事件 --> Obs["可观测性<br/>emit_component_status / get_current_trace_id"]
    Obs -- contextvar 流式队列 --> B
    B -- 调用 --> Map["异常映射引擎<br/>RegistryExceptionMapper → FailureContext"]
    Map -- metadata[user_friendly_hint] / category 当 error_code --> B
    B -- 调用 --> San["输入消毒管道<br/>asanitize()"]
    Tools["工具层（虚拟 FS / execute / write_todos / task / memory__store_note）"] -- 协议级耦合：工具名 + 参数键名 --> B
    FW["langchain.agents.middleware / langgraph"] -- 钩子签名 + override 语义 + ToolMessage 配对 --> B
    B -- 实例状态 --> Tel["telemetry._round_counter<br/>(缓存图跨请求共享)"]
```

## 耦合的特性

### 1. 与「DeepAgent 运行时」——配置位决定**切面是否存在**（控制耦合，高置信度）

切面数量不是常量，而是 `MiddlewareBuildContext` 的派生结果：

| 配置位 | 影响的切面 | 生效代码 |
|---|---|---|
| `spec.enable_in_task_compaction == False` | `context_window` 构建器返回 `None` → 该层**从管线中消失**（折叠、轮次预算、检查点门禁全部失效） | `_build_context_window()` |
| `effective_ws` 为空（`backend_profile == "ephemeral"` 或 `workspace_root` 未配） | `tool_sanitizer` 返回 `None` → 路径归一化与 `timeout` 剥离**全部失效** | `_build_tool_sanitizer()`、`factory.build_worker()` 中 `effective_ws` 的赋值 |
| `spec.enable_telemetry == False` | `telemetry` 仍会被构建，但 `emit_component_status` 不发事件，只留 `logger.info` | `_build_telemetry()` 传 `emit_telemetry` |
| `sanitizer` / `exception_mapper` 未注入 | `guard` 仍构建：前者回落默认 `InputSanitizationPipeline()`，后者退化为"不映射、原样抛出" | `DeepAgentGuardMiddleware.__init__` |

因此"治理能力是否在线"取决于上游配置，而不是本包代码——**读日志发现没有轮次心跳/没有路径报错，先查配置位，不要先怀疑切面 bug**。

### 2. 与「DeepAgent 运行时」——`max_rounds` 的散落硬编码（值耦合，高置信度）

同一语义的轮次预算出现在三处，且**没有一处读 `spec.max_rounds`**：

| 位置 | 值 | 作用对象 |
|---|---|---|
| `factory.build_worker()` | `max_rounds=55` | 主图 |
| `prepare_subagents()` | `max_rounds=14` | 每个子智能体 |
| `DeepWorkerSpec.max_rounds` | 默认 `10` | **无消费者**（死配置） |

### 3. 与「可观测性」——contextvar 承载的隐式上下文（中置信度）

`emit_component_status()` 从 `_stream_queue_var`（`contextvars.ContextVar`）取队列，取不到就**静默丢弃**。这意味着：
- 遥测事件能到达前端，依赖调用链在同一个 context（同一 asyncio task / 同一线程上下文）；
- 一旦中间件逻辑被调度到 `asyncio.to_thread`、`run_in_executor` 或新建未复制 context 的 Task，事件会无报错地消失。

`guard` 的 `map_deepagent_exception` 同样依赖 contextvar 取 `trace_id`（`get_current_trace_id()`），缺失时 `trace_id` 为空——异常标准化仍成功，但链路无法串联。

### 4. 与「异常映射引擎」——键名级契约（高置信度）

`DeepAgentExecutionError.__init__` 直接消费 `FailureContext` 的字段，其中两处是**字符串键耦合**：
- `failure_context.category` → 被当作 `error_code` 传给 `AgentBusinessError`；
- `failure_context.metadata.get("user_friendly_hint")` → 键名一旦在前端重命名，用户提示就会静默变 `None`。

### 5. 与「工具层」——工具名与参数键名就是协议（协议级耦合，高置信度，最容易静默失效）

| 字面量 | 出现在 | 改名的后果 |
|---|---|---|
| `{"ls","glob","grep","read_file","write_file","edit_file","delete"}`（`_VIRTUAL_FS_TOOLS`） | `tool_sanitizer` | 新工具名/改名工具**不再被路径归一化**，模型传 `/workspace/x` 时直接报"路径不存在" |
| `"execute"` + 参数 `"timeout"` | `tool_sanitizer` | `timeout` 不再被剥离，沙箱报参数不支持 → 无意义重试 |
| `"write_todos"` + `args["todos"]`、`t["status"]`、`t["content"]` | `context_window._extract_latest_todos` + 检查点门禁 | 提取不到 todos → 门禁**放行早退**（退化为无保护） |
| `"memory__store_note"`、`MemoryRef: info_xxx`、`write_file`/`edit_file` | 倒数第二轮 nudge 文案（自然语言提示） | 提示指向不存在的工具 → 模型空转一轮后仍被硬熔断 |
| `"task"` / `args["subagent_type"]` / `description` / `prompt` | `telemetry._format_tool_args_preview` | 只影响日志可读性（无功能风险） |
| `{"path","file_path"}` | `tool_sanitizer` | 工具改用 `p`/`filename` 等键名 → 归一化不生效 |

这一类耦合**不会抛异常**：切面照旧运行，只是匹配不到目标。

### 6. 与第三方框架 `langchain.agents.middleware` / `langgraph`（协议级耦合，中置信度）

- 依赖钩子名与签名：`abefore_agent(state, runtime)`、`awrap_model_call(request, handler)`、`awrap_tool_call(request, handler)`。
- 依赖 `ModelRequest.override(messages=..., tools=...)`、`ToolCallRequest.override(tool_call=...)` 的"派生新请求"语义——这是硬熔断与参数清洗的实现基础。
- 依赖 `ToolMessage.tool_call_id` 必须与被替换的原消息一致（折叠时保留），否则图在配对 `tool_calls` 时失败。
- 依赖 `AIMessage.response_metadata["finish_reason"] == "length"` 判定输出截断。
- 依赖 `AIMessage.tool_calls` 可被赋空列表（硬熔断后 `last_ai.tool_calls = []`）。
- 中断类异常按 `type(exc).__name__ in ("GraphInterrupt", "Interrupt")` 判断而**不是** `isinstance`——隐含"框架可能抛出不同模块下的同名类或包装类"这一经验假设。

### 7. 内部耦合：两套互不校对的轮次口径（高置信度）

| 口径 | 计算方式 | 用途 |
|---|---|---|
| `telemetry._round_counter` | 实例字段，`abefore_agent` 归零，每次 `awrap_model_call` +1 | 日志与 `component_status` 展示的"第 N 轮推理" |
| `context_window.current_round` | `sum(isinstance(m, AIMessage) for m in request.messages) + 1` | 硬熔断与倒数第二轮判定 |

两者数学上不保证相等（上下文折叠、`abefore_agent` 是否被调用、同一实例被多请求复用都会拉偏）；且前者的 **nudge 重入调用**（门禁/截断续推再调 handler）会额外增加计数。排障时若看到"遥测第 7 轮"而"熔断记作第 5 轮"，属预期现象而非 bug。

同时 `_round_counter` 是**实例状态**：`DeepAgentWorkerRunner` 缓存编译后的图，切面实例在进程内长期复用——并发多 `thread_id` 时计数会串话（详见 [[repos/infra/submodules/DeepAgent 中间件/constrains]] §3 并发）。

### 8. 切面顺序的隐式耦合（中置信度）

`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 的顺序不是装饰：`guard` 位于列表首位（外层），使 `tool_sanitizer`/`telemetry` 内层看到的仍是原始异常类型，再由 `guard` 统一映射为 `DeepAgentExecutionError` 并保留 `[TOOL_ERROR]` 降级分支。若把 `guard` 后移，`telemetry` 的 `type(exc).__name__` 与 `tool_error` 相位将记录已映射异常，原始异常类型信息丢失。洋葱"谁在外层"由框架按列表顺序决定——该语义不在本仓代码内，属推断（中置信度），改动顺序前请以实际栈验证。

## 耦合方式

| 对象 | 机制 | 方向 |
|---|---|---|
| `DeepWorkerSpec` 配置位 | **配置**：构建器读 `ctx.spec`/`ctx.effective_ws` 决定返回实例或 `None` | 上游→本子模块（单向） |
| 轮次预算 | **配置 + 值复制**：`max_rounds` 在调用点写死，不经 `spec` | 上游→本子模块（单向，存在漂移风险） |
| 可观测性 | **共享状态（contextvar）+ 事件**：写流式队列；读 trace_id | 本子模块→可观测性；上下文由执行环境注入 |
| 异常映射 | **直接调用 + 字符串键契约**（`category`、`metadata["user_friendly_hint"]`） | 本子模块→映射引擎 |
| 输入消毒 | **直接调用（async）**：`await sanitizer.asanitize(content)` | 本子模块→消毒管道 |
| 工具层 | **协议级**：共用工具名与参数键名，双方不互相 import | 双向（任一侧改名即失配） |
| 框架 | **协议级**：钩子签名、`override`、消息配对、`finish_reason` | 本子模块→框架（单向实现依赖） |
| 切面之间 | **调用顺序（洋葱嵌套）** | `guard` 外层 → `telemetry` → `context_window` → `tool_sanitizer` 内层 |
| `runner` 消息构造 | **形状耦合**：`abefore_agent` 消毒的是 `runner` 拼好的"extra_system_blocks + RAG 上下文 + 当前输入"单条 `HumanMessage` | `runner`→本子模块 |

## 解耦边界与注意

**改本子模块会牵连什么：**

1. **改工具集合或参数键名** → 必须同步改 `_VIRTUAL_FS_TOOLS`、`timeout` 剥离分支、`_extract_latest_todos` 的工具名/字段名、nudge 文案里的工具名。漏改不报错，只静默失效（见耦合 5）。
2. **改 `max_rounds` 语义** → 三处调用点（`factory` 55 / `subagents` 14 / `spec` 10 死配置）与 `context_window` 的"倒数第二轮 `== max_rounds - 1`"分支一起改；`max_rounds=1` 时倒数第二轮分支被 `max_rounds >= 2` 屏蔽，`max_rounds<=1` 时首轮即硬熔断。
3. **改虚拟路径规则** → 必须与 `infra/backends/permissions.py` 的白名单/根目录解析保持一致：本子模块只改"路径形状"，不改"是否允许访问"；工作区根改名会让 `resolved_ws.name` 前缀剥离规则整体偏移。
4. **改折叠策略**（`keep_recent`、`tool_msg_threshold`） → 必须保住 `tool_call_id` 配对与"头部到首条 `HumanMessage` 为止"的锚点；折叠掉 `tool_calls` 对应的 `ToolMessage` 会触发图配对错误。同时留意 `compact_tool_messages` 在无需折叠时返回**原列表对象**，调用方用 `!=` 比较决定是否 `request.override(...)`——改返回新对象会让每轮都多一次 override（性能与缓存命中影响）。
5. **改遥测事件字段**（`phase` 取值 `llm_thinking`/`tool_running`/`tool_done`/`tool_error`、`message` 文案） → 牵连前端/流式消费端的渲染与筛选（消费方不在本仓，低置信度）。
6. **改切面顺序** → 静默改变异常可见性与 `[TOOL_ERROR]` 降级时机（耦合 8）；子智能体若配了 `middleware_order` 子集，需一并检查——缺名会在 `build_pipeline` 时抛 `KeyError`，属"会炸"的一类，反而安全。
7. **改 `emit_component_status` 调用方式** → 不要引入线程/新 Task 边界（contextvar 丢失 → 遥测静默消失）。

**必须一起测的场景：**

- 并发两个 `thread_id` 走同一缓存图：验证 `telemetry` 轮次是否串号、`context_window` 轮次是否各算各的。
- `backend_profile="ephemeral"`（无 `effective_ws`）：验证工具路径报错是否如期出现（`tool_sanitizer` 缺席是设计行为，不是缺陷）。
- `enable_in_task_compaction=False`：验证长任务是否仍能依靠 `recursion_limit` 收场（轮次预算全失效）。
- 工具抛 `UnicodeError`：验证 `guard` 返回的是可操作提示 `ToolMessage` 而非标准化异常（该分支先于 `_raise_mapped_if_configured`）。
