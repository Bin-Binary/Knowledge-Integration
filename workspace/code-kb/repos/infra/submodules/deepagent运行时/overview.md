---
title: deepagent运行时
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/spec.py:DeepWorkerSpec
  - infra/deepagent/spec.py:extract_chat_models()
  - infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - infra/deepagent/subagents.py:prepare_subagents()
  - infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry.build_pipeline()
confidence: high
status: active
depends-on:
  - infra/backends/factory.py:BackendFactory.create()
  - infra/llm:ResilientChatModel
  - infra/skills/skill_loader:DeepAgentSkillLoader
  - protocols/integration:ToolRegistryProtocol
  - protocols/integration:SkillCatalogProtocol
---

# deepagent运行时

> 单体 DeepAgent 工作节点的「配置规范 → 编译装配 → 执行包装」三段式运行时：以不可变 `DeepWorkerSpec` 声明一个工作节点，由 `DeepAgentRuntimeFactory` 编译成 LangGraph 图，再由 `DeepAgentWorkerRunner` 以平台 `AgentPlugin` 契约懒加载并驱动执行。

## 职责边界

本子模块只负责「组装与驱动」，不负责工具实现、后端沙箱落地与模型容灾算法：

| 层 | 归本子模块 | 归外部 |
|---|---|---|
| 配置 | `DeepWorkerSpec` 不可变声明（worker_name / backend_profile / allowed_roots / recursion_limit …） | — |
| 装配 | 工具有效名过滤、技能目录解析、AGENTS.md 契约注入、中间件流水线、子智能体预处理 | 工具实现（`ToolRegistryProtocol`）、技能目录（`SkillCatalogProtocol`） |
| 编译 | 调 `create_deep_agent` 生成 `CompiledStateGraph` | 后端实例（[[repos/infra/submodules/受控后端与沙箱/overview]]） |
| 执行 | `RouteContext` → 消息列表 → `ainvoke` → `AgentResponse` | 模型容灾（`ResilientChatModel`） |

## 内部结构（5 个文件）

- `spec.py`：不可变配置模型 `DeepWorkerSpec`（`ConfigDict(frozen=True)`）、保留工具名常量 `DEEPAGENTS_RESERVED_TOOL_NAMES`、子智能体只读工具白名单 `SUBAGENT_INHERITED_READONLY_TOOLS`、模型提取函数 `extract_chat_models()`。
- `factory.py`：`DeepAgentRuntimeFactory.build_worker()` 单一编译入口，串起后端创建、工具收集与过滤、技能解析、AGENTS.md 契约、中间件链、子智能体准备与 `create_deep_agent` 调用。
- `runner.py`：`DeepAgentWorkerRunner` 平台 `AgentPlugin` 包装，同步 `__init__` + 首次调用异步懒编译缓存，负责输入消息构造、工具调用轨迹抽取、异常映射。
- `subagents.py`：`load_agents_contract()` 编译期渲染环境契约；`build_worker_middlewares()` 统一构建洋葱链；`prepare_subagents()` 为内部子智能体注入契约、只读工具白名单与独立中间件（`max_rounds=8`）。
- `middlewares/registry.py`：声明式注册中心 `DeepAgentMiddlewareRegistry`，默认序 `guard → telemetry → context_window → tool_sanitizer`，以 `MiddlewareBuildContext` 作为统一构建上下文。

## 关键设计取舍

1. **同步装配 + 异步懒编译**：`__init__` 不触碰 IO（工具授权是异步的），`ensure_compiled()` 在首次 `run` 时编译并缓存图实例，契合容器同步装配流程。
2. **容灾下沉**：`backup_model` 形参被显式丢弃（`_ = backup_model`），双模型容灾统一由 `ResilientChatModel` 承担，避免重复嵌套。
3. **保留名冲突前置拦截**：注册中心工具若与 DeepAgents 原生工具名（`ls`/`task`/`write_file` 等）撞名，告警丢弃而非报错。
4. **契约注入点唯一**：`AGENTS.md` 只在编译期读一次并渲染 `{{WORKSPACE_ROOT}}`/`{{OS_NAME}}`，主智能体与全部子智能体共享同一份文本。

## 关联

- 上层仓库总览：[[repos/infra/overview]]
- 架构定位：[[repos/infra/architecture]]
- 后端与沙箱落地：[[repos/infra/submodules/受控后端与沙箱/overview]]
- 接口清单：[[repos/infra/submodules/deepagent运行时/api-both]]
- 生命周期：[[repos/infra/submodules/deepagent运行时/state-transition]]

## 快速上手

```python
spec = DeepWorkerSpec(worker_name="kb-writer", system_prompt="...", backend_profile="ephemeral")
runner = DeepAgentWorkerRunner(spec, llm_client=llm, tool_registry=registry)
resp = await runner.run(RouteContext(current_input="..."))  # 首次调用自动 ensure_compiled
```
