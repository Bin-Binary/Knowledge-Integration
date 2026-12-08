---
title: DeepAgent 运行时装配 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run
  - sources/infra/deepagent/subagents.py:prepare_subagents
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
confidence: high
status: active
---

# 对外与对内接口

结论先行：对外只有 3 个真正需要调的入口——`build_worker(spec)`、`DeepAgentWorkerRunner.run(...)`、`extract_chat_models(...)`；其余（`prepare_subagents`、中间件注册表）属装配期内部协议。

## 对外接口

| 接口 | 签名要点 | 返回 | 典型调用方 |
|---|---|---|---|
| `build_worker(spec)` | 入参唯一：`DeepWorkerSpec` | 可执行 LangGraph 图 | 上层 graph / 应用启动期 |
| `DeepAgentWorkerRunner.run(...)` | 输入消息或输入状态 + 运行期上下文 | 结构化执行结果（含消息、中间件产出） | 上层 graph 节点 |
| `extract_chat_models(spec)` | spec | 解析出的 chat model 实例集合 | 预检/健康探测、测试 |
| `DeepWorkerSpec` | pydantic frozen 模型 | 装配契约 | 所有调用方 |
| `deepagent_runtime` 门面 | 重导出上述符号 | — | 历史代码兼容 |

> 门面 `infra/deepagent_runtime.py` 仅做重导出（`DeepWorkerSpec`、`DeepAgentRuntimeFactory`、`DeepAgentWorkerRunner`、`extract_chat_models`），新代码应直接从 `infra.deepagent` 导入。

## 对内接口（装配期内部协议）

| 接口 | 作用 | 约束 |
|---|---|---|
| `prepare_subagents(parent_spec, ...)` | 由父 spec 派生子智能体配置 | 只读工具白名单 `SUBAGENT_INHERITED_READONLY_TOOLS`；轮次上限收紧（短任务 8 轮、通用 55 轮量级） |
| 中间件注册表 | 按固定顺序装配 middleware | 顺序敏感，见 [[repos/infra/submodules/横切中间件链/api-both]] |
| `build_worker` 内部分步 | backend → models → tools → middlewares → subagents → graph | 任一步缺失都要显式降级而非静默跳过 |

## 接口契约要点

1. **单点入参**：`build_worker` 不接受散装 kwargs。新增能力应扩展 `DeepWorkerSpec` 字段，而不是加函数参数——这是本仓最硬的一条接口约束。
2. **run 的幂等性**：同一 spec 的图可复用于多次 run，但 run 之间不共享对话状态；跨轮状态由调用方保存在 graph 层。
3. **错误面**：装配期错误（配置非法、模型缺失）抛异常；执行期错误优先被中间件/异常映射收敛为结构化结果，不让栈溢出到上层。
4. **模型解析**：模型既可以直接给实例，也可给可解析的声明，`extract_chat_models` 负责统一解析——上层不要自己判断类型。

## 相关页面

- 规格字段定义：[[repos/infra/submodules/DeepAgent运行时装配/data-models]]
- 执行期状态：[[repos/infra/submodules/DeepAgent运行时装配/state-transition]]
- 已知限制：[[repos/infra/submodules/DeepAgent运行时装配/constrains]]
