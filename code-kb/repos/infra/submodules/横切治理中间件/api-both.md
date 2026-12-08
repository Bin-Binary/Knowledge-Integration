---
title: 横切治理中间件
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.register()
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
  - infra/deepagent/middlewares/__init__.py:_build_guard()
  - infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware.abefore_agent()
  - infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware.awrap_tool_call()
  - infra/deepagent/middlewares/bridge.py:map_deepagent_exception()
  - infra/deepagent/middlewares/context_window.py:compact_tool_messages()
  - infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path()
confidence: high
status: active
---

# 接口：横切治理中间件
> 对外仅暴露「注册中间件 / 构建中间件链」两组能力，外加一个可在链路外独立复用的异常标准化函数与两个纯函数工具。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `DeepAgentMiddlewareRegistry.register` | `(name: str) -> Callable[[MiddlewareBuilder], MiddlewareBuilder]`，类方法装饰器 | 以名字登记一个 builder；同名重复注册静默覆盖 | `name` 环节名 | 装饰器，原样返回 builder | — |
| `DeepAgentMiddlewareRegistry.build_pipeline` | `(ctx: MiddlewareBuildContext, order: Sequence[str] = DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER) -> List[AgentMiddleware]` | 按 order 依次实例化中间件并返回链；未注册名抛 `KeyError`，builder 返回 `None` 则跳过该环节 | `ctx` 不可变构建上下文；`order` 可覆盖默认顺序 | 中间件列表（可能为空） | — |
| `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` | `tuple[str, ...]` 常量 | 默认顺序 `("guard","telemetry","context_window","tool_sanitizer")`，决定包裹次序 | — | — | — |
| `map_deepagent_exception` | `(exc, *, mapper, worker_name, user_query=None, extra_metadata=None) -> DeepAgentExecutionError` | 将任意异常经 `RegistryExceptionMapper` 归一为标准化异常；已是 `DeepAgentExecutionError` 则原样返回 | `mapper` 必需 | `DeepAgentExecutionError`（携带 `FailureContext`） | [[global/contracts/失败上下文契约]] |
| `DeepAgentGuardMiddleware` | `AgentMiddleware` 子类，`__init__(*, worker_name, sanitizer=None, exception_mapper=None)` | `abefore_agent` 清洗最后一条 HumanMessage；`awrap_model_call`/`awrap_tool_call` 异常边界，`GraphInterrupt`/`Interrupt` 直接放行 | 未传 sanitizer/mapper 时走默认或关闭映射 | 见下 | — |
| `DeepAgentTelemetryMiddleware` | `__init__(*, worker_name, emit_telemetry=True)` | 轮次计数心跳、工具入参摘要/耗时/结果预览埋点 | `emit_telemetry=False` 时仅打日志 | 转发 handler 结果 | — |
| `DeepAgentContextWindowMiddleware` | `__init__(*, worker_name, keep_recent=12, tool_msg_threshold=500, enable_nudge=True, max_rounds=None)` | 折叠早期超长 ToolMessage；`max_rounds` 触发硬熔断（`tools=[]`）；伪终止拦截拉回工具循环 | 构造后不可变 | 可能改写的 `ModelResponse` | — |
| `DeepAgentToolSanitizerMiddleware` | `__init__(*, workspace_root=None)` | 在 `awrap_tool_call` 内修复 `path`/`file_path`，剥离 `execute` 的 `timeout` | `workspace_root` 为空时不做路径归一 | 改 args 后的 `ToolCallRequest` | — |
| `compact_tool_messages` | `(messages, *, keep_recent=12, tool_msg_threshold=500) -> List[BaseMessage]` | 纯函数：保留头部锚点与尾部最近 N 条，中间超长工具输出折叠为摘要，`tool_call_id` 保留配对 | 消息序列 | 新列表，不修改入参 | — |
| `normalize_to_virtual_path` | `(raw_path: str, resolved_ws: Path) -> str` | 纯函数：物理绝对路径/误加工作区名路径归一为 `/xxx` 虚拟路径 | 物理根 `Path` | 虚拟路径；越界返回原值 | — |

中间件回调统一签名：`abefore_agent(state, runtime)`、`awrap_model_call(request, handler)`、`awrap_tool_call(request, handler)`，均为 async。

## 调用方
- 组装侧：DeepAgent Worker 构建流程调用 `build_pipeline`，见 [[repos/infra/submodules/横切治理中间件/overview]]。
- 异常侧：`map_deepagent_exception` 由 guard 内部调用，并作为对外可复用入口被上层复用，见 [[repos/infra/flows/异常映射与失败上下文/主干流程]]。
- 工具侧：`normalize_to_virtual_path` 亦被沙箱路径处理复用（置信度：中）。
