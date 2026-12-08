---
title: deepagent运行时-接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.ensure_compiled()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.__init__()
  - infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - infra/deepagent/subagents.py:build_worker_middlewares()
  - infra/deepagent/subagents.py:prepare_subagents()
  - infra/deepagent/subagents.py:load_agents_contract()
  - infra/deepagent/spec.py:extract_chat_models()
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
confidence: high
status: active
---

# 接口：deepagent运行时

> 对外只暴露「构造执行器 + 驱动一次运行」两个关键面（`AgentPlugin` 契约），其余为编译期装配扩展点。

## 对外接口（调用方视角）

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `DeepAgentWorkerRunner.__init__` | `(spec: DeepWorkerSpec, llm_client, tool_registry, skill_catalog=None, middleware_registry=None, exception_mapper=None)` | 同步装配，零 IO | spec 与各注册中心句柄 | runner 实例（`_compiled_graph=None`） | `AgentPlugin` |
| `DeepAgentWorkerRunner.ensure_compiled` | `async () -> CompiledStateGraph` | 懒编译 + 缓存 | 无 | 图实例（缓存命中直接返回） | `create_deep_agent` |
| `DeepAgentWorkerRunner.run` | `async (context: RouteContext, history: Sequence = (), rag_block: str \| None = None) -> AgentResponse` | 驱动一次完整运行 | 路由上下文 + 历史 + RAG 块 | `AgentResponse` | 平台路由/插件层 |

## 编译期扩展点（装配方视角）

| 接口 | 签名/协议 | 职责 | 关键约束 |
|---|---|---|---|
| `DeepAgentRuntimeFactory.build_worker` | `async (spec) -> CompiledStateGraph` | 七步编译：后端→工具→技能→契约→中间件→子智能体→`create_deep_agent` | 唯一编译入口，勿绕过 |
| `DeepAgentMiddlewareRegistry.build_pipeline` | `(context: MiddlewareBuildContext) -> list` | 按 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 组装洋葱链 | 注册表按名字覆盖，缺失即跳过 |
| `build_worker_middlewares` | `(context, *, name_prefix, include_subagent_guard) -> list` | 主链/子链共用构建器 | 子链默认 `max_rounds=8` |
| `prepare_subagents` | `(spec, tools, contract, ...) -> Dict[str, dict]` | 把内部子智能体声明转为 DeepAgents 子图规格 | 只注入只读工具白名单 |
| `load_agents_contract` | `(path, workspace_root) -> str` | 读 `AGENTS.md` 并渲染 `{{WORKSPACE_ROOT}}`/`{{OS_NAME}}` | 编译期仅读一次 |
| `extract_chat_models` | `(spec) -> Tuple[BaseChatModel, ...]` | 提取主/备模型句柄 | `backup_model` 被丢弃，容灾下沉 |

## 调用契约要点

- **协议适配**：`AgentResponse` 由 `run()` 内部从图输出抽取（`steps` + `final_answer`），无工具调用时补一条 `deepagent_direct_reply`，保证上层步进视图一致。
- **异常面**：默认将任意异常收敛为 `AgentResponse(status=FAILED)`；仅当显式注入 `exception_mapper` 或命中 `GraphInterrupt`/`Interrupt`/`DeepAgentExecutionError` 时向上抛出。
- **配置不可变**：`DeepWorkerSpec` 为 frozen pydantic 模型，接口层无 setter，变更须新建 spec 与新 runner。

## 关联

- [[repos/infra/overview]]、[[repos/infra/architecture]]、[[repos/infra/submodules/受控后端与沙箱/overview]]
- 状态语义见 [[repos/infra/submodules/deepagent运行时/state-transition]]，硬约束见 [[repos/infra/submodules/deepagent运行时/constrains]]
