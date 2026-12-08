---
title: DeepAgent 运行时装配 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner
  - sources/infra/deepagent/subagents.py:prepare_subagents
confidence: high
status: active
depends-on:
  - infra/受控文件后端与路径安全
  - infra/LLM容灾适配
  - infra/工具技能与MCP扩展
  - infra/可观测性与向量检索
---

# DeepAgent 运行时装配

结论先行：`infra/deepagent` 把「声明式 Worker 规格 → 可执行 LangGraph 图」的装配过程封装成一次 `build_worker(spec)`，再用 `DeepAgentWorkerRunner` 加职责链式中间件把它跑起来。上层只需要写一个 `DeepWorkerSpec`，不需要认识 LangGraph。

## 定位与边界

- 属于 `infra` 层的运行时内核：向下依赖 `backends`（文件/shell）与 `llm`（模型容灾），向上对 `graphs` 暴露"一个函数造 worker、一个对象跑 worker"。
- **不承载业务语义**：prompt 内容、工具选择、子智能体职责都由调用方以 spec 传入。
- 不做持久化：会话状态、checkpoint 属于上层 graph 层的职责。

## 成员构成

| 文件 | 职责 |
|---|---|
| `deepagent/spec.py` | `DeepWorkerSpec`：冻结的 pydantic 模型，唯一装配输入契约 |
| `deepagent/factory.py` | `build_worker`：装配 backend、模型、工具、中间件、子智能体，产出图 |
| `deepagent/runner.py` | `DeepAgentWorkerRunner`：持有图缓存、编排一次执行并归一化结果 |
| `deepagent/subagents.py` | `prepare_subagents` + 子智能体只读工具继承白名单 |
| `deepagent/middlewares/` | 中间件实现与注册表，见 [[repos/infra/submodules/横切中间件链/overview]] |

成员详页：[[repos/infra/submodules/DeepAgent运行时装配/api-both]]｜[[repos/infra/submodules/DeepAgent运行时装配/feature-coupling]]｜[[repos/infra/submodules/DeepAgent运行时装配/state-transition]]｜[[repos/infra/submodules/DeepAgent运行时装配/constrains]]｜[[repos/infra/submodules/DeepAgent运行时装配/data-models]]

## 装配链路（一句话版）

`DeepWorkerSpec` → `build_worker` 装配 backend/模型/工具/中间件 → LangGraph 图（带缓存）→ `DeepAgentWorkerRunner.run` 注入输入执行 → 归一化输出。

完整细节见 [[repos/infra/flows/DeepAgent端到端执行流程/主干流程]]。

## 关键设计点

1. **规格不可变**：`DeepWorkerSpec` 冻结（`frozen=True`），装配期不再允许就地改字段，避免"造完图又被改规格"的隐性不一致。
2. **子智能体是投影不是克隆**：子智能体从父 spec 派生，只继承 `SUBAGENT_INHERITED_READONLY_TOOLS` 白名单里的只读工具，写权限必须显式授予。
3. **图缓存**：同一 spec 重复执行复用已编译图，省掉 LangGraph 编译开销；缓存键需与 spec 变化保持一致（受限细节见 [[repos/infra/submodules/DeepAgent运行时装配/constrains]]）。
4. **门面兼容**：`infra/deepagent_runtime.py` 只是向后兼容门面，实际实现全部在子包内。

## 依赖关系

- 依赖：[[repos/infra/submodules/受控文件后端与路径安全/overview]]、[[repos/infra/submodules/LLM容灾适配/overview]]、[[repos/infra/submodules/工具技能与MCP扩展/overview]]、[[repos/infra/submodules/可观测性与向量检索/overview]]
- 被依赖：上层 graph 层（本工作区未 ingest）、[[repos/infra/usecases/构建并运行DeepAgentWorker]]
- 所属仓库：[[repos/infra/overview]]｜架构位置：[[repos/infra/architecture]]
