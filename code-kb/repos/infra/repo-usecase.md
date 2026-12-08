---
title: infra 仓级行为场景清单
type: repo-usecase
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.ensure_compiled()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/skills/catalog_loader.py:SkillCatalog.list_skills_for_agent()
  - sources/infra/exceptions.py:AgentBusinessError.to_failure_metadata()
confidence: medium
status: active
---

# infra 仓级行为场景清单

本仓可**独立理解**的行为场景（不读上层业务也能读懂 infra 在做什么）。每场景一句目标 + 入口 + 要点。工作区级用例（跨仓视角）见 [[global/usecases/受控Agent任务执行]]。

## S1 装配一个 Worker
**目标**：把模型、工具、技能、后端、中间件组装成可执行的 DeepAgent 图。
**入口**：`DeepAgentWorkerRunner.__init__()` → `ensure_compiled()` → `DeepAgentRuntimeFactory.build_worker(...)`。
**要点**：同步构造、异步懒编译并缓存；模型经 `extract_chat_models` 归一化为主备双模。
**归属**：[[repos/infra/submodules/深度智能体运行时/overview]] · 流程 [[repos/infra/flows/Worker装配与执行链/主干流程]]

## S2 发起一次受控问答
**目标**：接收 `RouteContext`，产出 `AgentResponse` + `AgentStep` 轨迹。
**入口**：`DeepAgentWorkerRunner` 执行方法 → `_build_input_messages(context, extra_system_blocks)` → `_extract_steps_and_answer(messages)`。
**要点**：历史仅取 `safe_history[-6:]` 防上下文膨胀；`rag_context` 以「【内部知识库参考资料】」块注入；结果转 `AgentResponse / AgentStatus / AgentStep`。
**归属**：[[repos/infra/submodules/横切治理中间件/overview]] · 流程 [[repos/infra/flows/Worker装配与执行链/主干流程]]

## S3 跑一次沙箱命令
**目标**：在受控边界内允许 Agent 读写文件与执行 shell。
**入口**：`BackendFactory.create(profile=...)`，profile ∈ `ephemeral` / `wiki_restricted` / `local_sandbox`。
**要点**：`local_sandbox` + `enable_shell=True` 返回 `GuardedLocalSandboxBackend(timeout_sec=DEFAULT_SHELL_TIMEOUT_SEC)`；所有写操作先过 `WorkspacePathGuard`（白名单 root + 敏感文件黑名单 + 声明式 `PathAccessRule`）；`wiki_restricted` 强制 `gold/**`、`release/**` 只读。
**归属**：[[repos/infra/submodules/受控执行后端/overview]] · 流程 [[repos/infra/flows/沙箱命令执行与护栏/主干流程]]、[[repos/infra/flows/受控文件读写与路径校验/主干流程]]

## S4 加载技能扩展
**目标**：让 Agent 获得外部 `SKILL.md` 定义的能力与指令。
**入口**：`SkillCatalog(manifest, manifest_dir)` 构造期扫描；运行时 `list_skills_for_agent(agent)` / `get_skill_instruction(agent, skill)`。
**要点**：权限 = `skills.global ∪ skills.agents[agent]`，`"*"` 通配放开全部；越权抛 `integration.skill_access_denied`；frontmatter 缺 `name` 则整份技能被跳过并记 error 日志。
**归属**：[[repos/infra/submodules/工具与扩展注册/overview]] · 流程 [[repos/infra/flows/工具聚合与注册发现/主干流程]]

## S5 失败上报
**目标**：把预期异常转成前端可读的错误码 + 中文提示 + 结构化元数据。
**入口**：业务层 `raise AgentBusinessError(...)`；上层读 `error_code` / `user_friendly_hint` / `to_failure_metadata()`；或经 `RegistryExceptionMapper.map_deepagent_exception()` 统一映射。
**要点**：`DeepAgentTelemetryMiddleware` 在工具异常时打 `❌ Tool FAILED` 并 emit `tool_error` 后**原样抛出**；`GraphInterrupt/Interrupt` 免拦截（保留断点恢复）。
**归属**：[[repos/infra/submodules/异常体系与映射/overview]] · 流程 [[repos/infra/flows/异常映射与失败上下文/主干流程]]

## S6 观测与质量评估
**目标**：为一次任务留下 trace 与质量分数。
**入口**：`@log_execution("<事件名>")` 装饰器 + `EvaluationObservation` → `ObservationSinkProtocol.record()`。
**归属**：[[repos/infra/submodules/可观测性与质量治理/overview]]

> [!note] 缺口（confidence: medium）
> S2 的执行方法名未在读取片段中出现（应为 `run` 系列），`build_worker` 完整签名未全文核对。补证后可将本页升级为 high。
