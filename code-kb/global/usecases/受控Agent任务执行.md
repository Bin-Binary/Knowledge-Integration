---
title: 受控 Agent 任务执行
type: use-case
created: 2026-12-08
updated: 2026-12-08
repo: global
sources:
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.ensure_compiled()
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner._extract_steps_and_answer()
confidence: medium
status: active
entry-point:
  - repos/infra/deepagent/runner.py:DeepAgentWorkerRunner.run()
domain:
  - 智能体运行时
  - 受控执行
actors:
  - 上层 graphs 编排节点（依赖 infra 装配 Worker）
---

# 用例：受控 Agent 任务执行
> 跨仓视角：一次业务任务从上层编排落到 infra——`graphs` 只负责决定「什么时候跑、跑哪个 Worker、带什么上下文」，真正的装配、护栏与轨迹抽取全部由 infra 承担；触发方式是编排节点拿到 `RouteContext` 后调用 `DeepAgentWorkerRunner.run()`。

## 前置条件
- 上层已完成意图拆解与路由，产出 `RouteContext`（`current_input`、`safe_history`、可选 `rag_context`）。
- 容器以同步方式装配 Runner：`DeepAgentWorkerRunner(spec, llm_client=..., tool_registry=..., skill_catalog=..., exception_mapper=..., sanitizer=..., checkpointer=..., extra_tools=...)`；构造期不联网、不建图。
- 领域工具由 `components` 注册进 `ToolRegistry`，infra 只按 `worker_name` 取，不关心业务语义。

## 端到端编排
1. **跨仓入口（graphs → infra）** — 编排节点持 Runner 句柄调用 `run(context, thread_id=...)`；`thread_id` 存在时写入 `configurable`，配合 checkpointer 支持断点续跑。装配与执行细节见 [[repos/infra/flows/Worker装配与执行链/主干流程]]。
2. **懒编译与一次成型** — `ensure_compiled()` → `DeepAgentRuntimeFactory.build_worker(...)`：先 `BackendFactory.create()` 固定执行边界，再聚合工具、解析技能、加载 AGENTS 契约、拼中间件与子智能体，最后 `create_deep_agent(...)`。参见 [[repos/infra/submodules/深度智能体运行时/overview]]。
3. **受控边界（infra → 宿主）** — 文件读写与 shell 全部经 Guarded backend；`ephemeral` 走内存态，`wiki_restricted` 使 `gold/**`、`release/**` 只读，`local_sandbox` 才解锁真实文件系统与 `execute`。见 [[repos/infra/flows/受控文件读写与路径校验/主干流程]] 与 [[repos/infra/submodules/受控执行后端/overview]]。
4. **上下文注入** — infra 侧统一 `safe_history[-6:]` + 「【内部知识库参考资料】」块 + `current_input`，上层无需自行拼 message 列表。
5. **执行与轨迹回吐** — 结果转 `AgentResponse(status=COMPLETED, final_answer, steps=[AgentStep...])`，`metadata` 带 `worker_name` / `backend_profile` / `executed_tool_calls`，上层据此渲染步骤面板。
6. **失败分支** — 异常按「中断优先 → 已映射异常直抛 → mapper 翻译 → FAILED 兜底」处理，交付上层或前端，见 [[global/usecases/任务失败降级与上报]]。

## 涉及业务域
[[global/domains/Agent运行时域]] · [[global/domains/受控执行域]] · [[repos/infra/submodules/工具与扩展注册/overview]]

## 关键判定点 / 验收
- 上层不得绕过 Runner 直接调模型或直写文件系统，否则护栏失效（职责边界见 [[repos/infra/submodules/受控执行后端/overview]]）。
- `backend_profile` 由 spec 决定而非调用点决定，保证同一 Worker 的执行边界可预期。
- 验收：一次成功任务返回 `COMPLETED` 且 `steps` 完整；有工具调用时 `executed_tool_calls` 与 `steps` 长度一致。

## 风险链
[[repos/infra/constraints#上层不得绕过 Backend]] · [[repos/infra/resource-analysis#上下文窗口与历史截断]]
