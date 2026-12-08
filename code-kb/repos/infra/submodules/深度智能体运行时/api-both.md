---
title: 深度智能体运行时
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/deepagent/factory.py:_filter_non_conflicting_tools()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/deepagent/runner.py:ensure_compiled()
  - sources/infra/deepagent/subagents.py:build_worker_middlewares()
  - sources/infra/deepagent/subagents.py:prepare_subagents()
  - sources/infra/deepagent/subagents.py:load_agents_contract()
  - sources/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.register()
  - sources/infra/deepagent/spec.py:extract_chat_models()
confidence: high
status: active
---

# 接口：深度智能体运行时
> 对外提供「免关心 LangGraph 细节」的构建入口与执行器入口：`build_worker` 产出编译图，`DeepAgentWorkerRunner` 负责执行与结果规约；扩展点由中间件注册中心与 `DeepWorkerSpec` 承载。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `DeepAgentRuntimeFactory.build_worker()` | `async classmethod(spec, *, primary_model, backup_model=None, tool_registry=None, skill_catalog=None, exception_mapper=None, sanitizer=None, checkpointer=None, extra_tools=())` | 装配并编译单体工作节点图（异步，工厂无状态） | `spec`: `DeepWorkerSpec` 冻结配置，全局共享只读；`backup_model` 仅为向后兼容保留（未被使用） | `CompiledStateGraph`（可 `ainvoke`） | — |
| `DeepAgentWorkerRunner.__init__()` | 同步构造 `(spec, *, llm_client, ...)` | 契合容器同步装配，仅保存依赖不编译 | `llm_client` 任意包装形态，经 `extract_chat_models` 归一化 | 执行器实例（图引用首次调用后缓存） | — |
| `DeepAgentWorkerRunner.ensure_compiled()` | `async () -> CompiledStateGraph` | 首次调用懒编译，结果缓存复用（非线程安全，缓存写在实例字段） | 无 | 编译图 | — |
| `DeepAgentWorkerRunner.run()` | `async (context, *, extra_system_blocks=(), thread_id=None) -> AgentResponse` | 执行图并把消息轨迹规约为 `AgentStep` 列表 | `context`: `RouteContext`（历史取末 6 条、RAG 块与当前输入拼接）；`thread_id` 有值才注入 `configurable` | `AgentResponse`（COMPLETED/FAILED；GraphInterrupt 与 `DeepAgentExecutionError` 直接上抛，其余按 `exception_mapper` 映射） | [[global/contracts/DeepWorkerSpec装配契约]] |
| `DeepAgentMiddlewareRegistry.register()` | 类装饰器 `(name) -> builder` | 声明式登记中间件构建器（进程级全局注册表） | `name` 链位名；builder 签名 `(MiddlewareBuildContext) -> Optional[AgentMiddleware]`，返回 None 表示跳过该环 | 原 builder | — |
| `DeepAgentMiddlewareRegistry.build_pipeline()` | `classmethod(ctx, order=DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER)` | 按顺序装配中间件链 | `ctx`: `MiddlewareBuildContext(scoped_name, spec, effective_ws, sanitizer, exception_mapper, max_rounds)` | `List[AgentMiddleware]`；未注册的链位抛 `KeyError` | — |
| `build_worker_middlewares()` | 关键字函数 `(*, scoped_name, spec, effective_ws, sanitizer, exception_mapper, max_rounds, order)` | 构造上下文并委托注册中心，主图/子图共用 | 同上，`max_rounds` 由调用方指定 | 中间件列表 | — |
| `prepare_subagents()` | `(spec, *, safe_tools, effective_ws, agents_contract="", sanitizer, exception_mapper)` | 为子智能体注入 AGENTS.md 契约后缀、独立中间件链与工具白名单 | 同上 | `Optional[List[Dict]]`，无子智能体返回 None | — |
| `load_agents_contract()` | `(workspace_root) -> str` | 编译期读取工作区 `AGENTS.md` 并替换 `{{WORKSPACE_ROOT}}`/`{{OS_NAME}}` | 工作区根；空值或文件缺失返回空串 | 契约文本 | — |
| `extract_chat_models()` | `(llm_client) -> (BaseChatModel, Optional[BaseChatModel])` | 从任意适配器洋葱中剥离出主/备模型，已归一化则原样透传 | `llm_client`（最多向下 5 层探测 `_primary`/`_inner`） | 主模型/备份模型；无法提取抛 `TypeError` | — |

## 调用方
- 业务 AgentPlugin 容器装配：`DeepAgentWorkerRunner` 同步构造 + 异步 `run()`，见 [[repos/infra/flows/Worker装配与执行链/主干流程]]
- 兼容门面 `deepagent_runtime.py` 统一转发上述入口（对外可见 API 不变）
- 中间件实现方通过 `DeepAgentMiddlewareRegistry.register` 反向注册，见 [[repos/infra/submodules/深度智能体运行时/feature-coupling]]
