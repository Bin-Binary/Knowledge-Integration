---
title: DeepAgent 中间件
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - repos/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.register()
  - repos/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
  - repos/infra/deepagent/middlewares/__init__.py:_build_guard()
  - repos/infra/deepagent/middlewares/bridge.py:map_deepagent_exception()
  - repos/infra/deepagent/middlewares/context_window.py:compact_tool_messages()
  - repos/infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path()
  - repos/infra/deepagent/subagents.py:build_worker_middlewares()
confidence: high
status: active
---

# 接口：DeepAgent 中间件
> 上游只有两个稳定入口：`register()` 声明切面、`build_pipeline()` 按序装配；四个切面类分别实现 `AgentMiddleware` 的钩子，另有两个纯函数（`compact_tool_messages`、`normalize_to_virtual_path`）与一个异常映射函数（`map_deepagent_exception`）被同仓其它模块直接调用。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `DeepAgentMiddlewareRegistry.register` | `@classmethod register(name: str) -> Callable[[MiddlewareBuilder], MiddlewareBuilder]`（装饰器，进程级副作用） | 把构建器登记到类级 `_BUILDERS: Dict[str, MiddlewareBuilder]`；同名再注册为**静默覆盖**，无重复保护 | `name`：管线名（`"guard"`/`"telemetry"`/`"context_window"`/`"tool_sanitizer"`） | 原样返回被装饰函数 | — |
| `DeepAgentMiddlewareRegistry.build_pipeline` | `@classmethod build_pipeline(ctx: MiddlewareBuildContext, order: Sequence[str] = DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER) -> List[AgentMiddleware]`（同步、无 I/O） | 按 `order` 顺序调用构建器，**跳过返回 `None` 的可选切面**；未注册名抛 `KeyError`（错误消息带已注册名单） | `ctx` 不可变上下文；`order` 顺序即装配顺序 | 中间件列表，直接传给 `create_deep_agent(middleware=...)` | — |
| `MiddlewareBuildContext` | `@dataclass(frozen=True)`；字段 `scoped_name: str`、`spec: DeepWorkerSpec`、`effective_ws: Optional[str]`、`sanitizer: Optional[InputSanitizationPipeline]`、`exception_mapper: Optional[RegistryExceptionMapper]`、`max_rounds: Optional[int]` | 构建器唯一信息源；冻结后不可在构建器内改字段（要变只能新建） | — | — | — |
| `build_worker_middlewares` | `build_worker_middlewares(*, scoped_name, spec, effective_ws, sanitizer=None, exception_mapper=None, max_rounds=None, order=...) -> List[Any]`（`infra.deepagent.subagents`） | 上游封装层：把关键字参数打包成 `MiddlewareBuildContext` 再委托 `build_pipeline` | 同上 | 中间件列表 | — |
| `DeepAgentGuardMiddleware` | `__init__(*, worker_name: str, sanitizer: Optional[InputSanitizationPipeline] = None, exception_mapper: Optional[RegistryExceptionMapper] = None)`；钩子 `abefore_agent` / `awrap_model_call` / `awrap_tool_call` | 入口消息消毒 + 异常标准化边界 | `worker_name` 兼作 `failed_stage`；`sanitizer`/`mapper` 为空时分别降级为"默认管线实例"/"不映射原样抛出" | `abefore_agent` 返回 `{"messages": [...]}`（**仅在内容被改动时**）或 `None`；工具侧 `UnicodeError` 返回 `ToolMessage` 而非抛出 | — |
| `DeepAgentTelemetryMiddleware` | `__init__(*, worker_name: str, emit_telemetry: bool = True)`；钩子 `abefore_agent` / `awrap_model_call` / `awrap_tool_call` | 轮次心跳与工具耗时遥测 | `worker_name` 写入日志与 `component_status` 前缀 | 无（`abefore_agent` 显式返回 `None`，`awrap_*` 透传 handler 结果或原样重抛） | — |
| `DeepAgentContextWindowMiddleware` | `__init__(*, worker_name: str, keep_recent: int = 12, tool_msg_threshold: int = 500, enable_nudge: bool = True, max_rounds: Optional[int] = None)`；钩子 **仅** `awrap_model_call` | 滑动折叠 + 两段式轮次预算 + 检查点门禁 + 截断续推 | `max_rounds=None` 时**完全不触发**预算逻辑（只做折叠） | `ModelResponse`；可能因门禁/截断续推而**再调用一次 handler** | — |
| `DeepAgentToolSanitizerMiddleware` | `__init__(*, workspace_root: Optional[str] = None)`；钩子 `awrap_tool_call` | 虚拟文件工具路径归一化、`execute` 的 `timeout` 剥离 | `workspace_root` 为空 → `_resolved_ws=None` → 只保留 `timeout` 剥离 | `handler(sanitized_request)` 的结果，**不改变工具返回内容** | — |
| `compact_tool_messages` | `compact_tool_messages(messages: Sequence[BaseMessage], *, keep_recent: int = 12, tool_msg_threshold: int = 500) -> List[BaseMessage]` | 三区切分（头锚点 / 中段折叠 / 尾段保真）的纯函数 | 全量消息序列 | 新列表；`len <= keep_recent + 2` 或尾部不足以折叠时**直接返回原列表**（同一对象，可用 `is` 判断） | — |
| `normalize_to_virtual_path` | `normalize_to_virtual_path(raw_path: str, resolved_ws: Path) -> str`（纯函数，无异常） | 物理绝对路径 / 重复根前缀 → 标准虚拟路径 `/xxx` | `resolved_ws` 已 `resolve()` 的 Path，根名取 `.name` | 归一化路径；相对路径越界或 `relative_to` 失败时返回**原始字符串** | — |
| `map_deepagent_exception` | `map_deepagent_exception(exc: Exception, *, mapper: RegistryExceptionMapper, worker_name: str, user_query: Optional[str] = None, extra_metadata: Optional[Dict[str, Any]] = None) -> DeepAgentExecutionError` | 用 `get_current_trace_id()` + `failed_stage=worker_name` 调映射器，包装成不可变 `DeepAgentExecutionError` | 已是 `DeepAgentExecutionError` 时**原样返回同一对象** | `DeepAgentExecutionError` | — |
| `DeepAgentExecutionError` | `__init__(failure_context: FailureContext)`，继承 `infra.exceptions.AgentBusinessError` | 运行时标准化异常载体：`message=error_message`、`error_code=category`、`raw_output`、`user_friendly_hint=metadata["user_friendly_hint"]`、`metadata=dict(metadata)` | `FailureContext` | 可安全跨层冒泡的异常 | — |

> 内部 helper（`_extract_latest_todos`、`_format_tool_args_preview`、`_format_result_preview`、`_sanitize_tool_request`、`_raise_mapped_if_configured`、`_extract_last_ai_message`）不对外暴露，语义见 [[repos/infra/submodules/DeepAgent 中间件/data-models]] 与 [[repos/infra/submodules/DeepAgent 中间件/state-transition]]。

## 调用方

**本仓：**

| 调用方 | 用了什么 | 位置 |
|---|---|---|
| `DeepAgentRuntimeFactory.build_worker` | `build_worker_middlewares(..., max_rounds=55)` → `create_deep_agent(middleware=...)`；`create_deep_agent` 之前一律经 [[repos/infra/submodules/DeepAgent 中间件/overview]] 描述的装配流程 | `infra/deepagent/factory.py` |
| `prepare_subagents` | `build_worker_middlewares(..., scoped_name=f"{worker}/{sa_name}", max_rounds=14, order=subagent.middleware_order)`，为每个子智能体建独立链 | `infra/deepagent/subagents.py` |
| `DeepAgentWorkerRunner.run` / `ensure_compiled` | `map_deepagent_exception`（顶层兜底）与 `DeepAgentExecutionError`（短路判断） | `infra/deepagent/runner.py` |
| 兼容门面 `infra/middlewares/deepagent_bridge.py` / `deepagent_context_window.py` / `deepagent_telemetry.py` / `deepagent_tool_sanitizer.py` | 纯 `re-export`，保持旧 import 路径可用（4 文件合计 29 行） | `infra/middlewares/` |
| 新增自定义切面（扩展点） | `@DeepAgentMiddlewareRegistry.register("xxx")` + 追加到 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`，如需局部生效则用 `middleware_order` | `infra/deepagent/middlewares/__init__.py`（README §5 三步法） |

**跨仓：**

暂无已知跨仓调用方。`component_status` 事件的实际消费者（前端/流式通道）在本仓之外，属观测数据消费方而非接口调用方（置信度：中）。

**边界说明**：本子模块不被同仓其它模块"依赖其内部实现"，只被 `deepagent` 父模块与兼容门面引用——依赖方向单向下行，见 [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]]。

**接口层必读约束**（细节见 [[repos/infra/submodules/DeepAgent 中间件/constrains]]）：`order` 里的名字必须已在导入期注册，否则 `build_pipeline` 抛 `KeyError`；构建器返回 `None` 即"该配置下裁剪此切面"；`max_rounds` 由调用点写死（主图 55 / 子图 14），`DeepWorkerSpec.max_rounds` 目前无消费者。
