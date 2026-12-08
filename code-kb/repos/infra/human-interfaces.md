---
title: infra 人机接口面
type: human-interfaces
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/subagents.py:build_worker_middlewares()
  - sources/infra/skills/catalog_loader.py:SkillCatalog.list_skills_for_agent()
  - sources/infra/deepagent/middlewares/telemetry.py:DeepAgentTelemetryMiddleware
  - sources/infra/observability/core.py:emit_component_status()
  - sources/infra/exceptions.py:AgentBusinessError.user_friendly_hint
confidence: medium
status: active
---

# infra 人机接口面

本仓不含 HTTP/CLI 端点，其「人机接口」由五类面向使用者的契约面构成：配置对象、契约文件、技能目录、遥测事件、异常提示语。改动任一面即改变 Agent 的外部可观察行为。

## 1. 配置接口：`DeepWorkerSpec`
`deepagent/spec.py` 的 `DeepWorkerSpec` 是装配 Worker 的唯一声明式入口，由上层平台构造后交给 `DeepAgentWorkerRunner(spec, llm_client, tool_registry=, skill_catalog=, exception_mapper=, sanitizer=, checkpointer=, extra_tools=)`。模型侧经 `extract_chat_models(llm_client)` 归一化为 `(primary_model, backup_model)` 主备双模。`__init__` 同步完成校验，编译异步懒加载（`ensure_compiled()`），首次调用后缓存图实例。字段与语义见 [[repos/infra/submodules/深度智能体运行时/data-models]]。

## 2. 契约文件接口：`AGENTS.md`
`deepagent/subagents.py` 在编译期加载工作区根 `AGENTS.md` 公共环境契约，渲染 `{{WORKSPACE_ROOT}}`、`{{OS_NAME}}` 等动态变量，以 `contract_suffix` 追加到每个子智能体 `system_prompt`；未显式配置中间件时按 `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER` 调 `build_worker_middlewares(scoped_name=...)`（子智能体默认 `max_rounds=8`）。**「以文档作为接口」是本仓最重要的约定**：改 AGENTS.md 即改变所有 Agent 行为。

## 3. 技能目录接口：`SKILL.md`
`SkillCatalog(manifest, manifest_dir)` 解析清单 `skills.dirs`，扫描 `<dir>/*/SKILL.md`，提取 YAML Frontmatter 的 `name`（必填）与 `description`，`has_scripts` 由是否存在 `scripts/` 判定。可见性 = `skills.global` ∪ `skills.agents[agent]`，支持 `"*"` 通配（新增目录免改配置）。对外仅三个入口：`list_skills_for_agent()`、`get_skill_instruction()`、`all_skill_names`。

## 4. 遥测事件接口
`DeepAgentTelemetryMiddleware.emit_telemetry` 控制是否调用 `emit_component_status(text, phase=...)`，phase ∈ `llm_thinking` / `tool_running` / `tool_done` / `tool_error`。文本形如 `[{worker}] 第 N 轮推理决策中 (上下文 M 条消息)...`；日志事件名固定为 `[DeepAgent:<worker>] 🧠 LLM Round #N`、`🔧 Tool START`、`✅ Tool DONE (xxms) -> preview`、`❌ Tool FAILED`。入参预览优先取 `file_path/path/command/pattern/query/doc_path/action/url`，`task` 调用特判为 `subagent=..., task=...`，截断 160 字符。下游 sink 见 [[repos/infra/submodules/可观测性与质量治理/overview]]。

## 5. 异常提示语接口
`AgentBusinessError(message, error_code, raw_output, user_friendly_hint, metadata)`：`error_code` / `user_friendly_hint` / `to_failure_metadata()` 三件套直接喂给前端。点分码见 [[repos/infra/submodules/异常体系与映射/overview]]。

## 6. 工具名即 Agent 可见接口
Agent 侧接口即注册工具名（`tool_by_name`）；子智能体可用 `tools: ["name"]` 白名单显式继承，未指定则自动继承只读工具集。见 [[repos/infra/submodules/工具与扩展注册/overview]]。

> [!warning] 已知缺口（confidence: medium）
> `AGENTS.md` 加载函数的具体实现体未逐行核实（仅见调用点与 README 描述）；`emit_component_status` 的下游通道（SSE/WebSocket）未确认。上层消费方见 [[repos/infra/api-surface]]。
