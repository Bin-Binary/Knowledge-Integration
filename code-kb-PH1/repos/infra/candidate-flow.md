---
title: infra 候选流程清单
type: candidate
created: 2026-12-08
updated: 2026-12-09
repo: infra
sources:
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/llm/resilient_model.py:ResilientChatModel
confidence: high
status: active
---

# infra 候选流程清单

结论先行：本仓识别到 8 条可独立追踪的行为流程，按"对下游复用的价值 × 调用频次"排序，前 3 条进入深挖。

| 分析顺序 | 流程 | 入口证据 | 涉及子模块 | 状态 |
|---|---|---|---|---|
| 1 | DeepAgent Worker 端到端执行 | `sources/infra/deepagent/runner.py:run` | [[repos/infra/submodules/DeepAgent运行时装配/overview]]、[[repos/infra/submodules/横切中间件链/overview]] | 已深挖 |
| 2 | LLM 调用容灾与自愈 | `sources/infra/llm/resilient_model.py:invoke` | [[repos/infra/submodules/LLM容灾适配/overview]] | 已深挖 |
| 3 | 工具自发现注册与技能/MCP 装载 | `sources/infra/tools/registry.py:AggregatedToolRegistry` | [[repos/infra/submodules/工具技能与MCP扩展/overview]] | 已深挖 |
| 4 | 受控文件后端读写与路径校验 | `sources/infra/backends/filesystem.py` | [[repos/infra/submodules/受控文件后端与路径安全/overview]] | 待深挖 |
| 5 | 沙箱命令执行与超时回收 | `sources/infra/backends/sandbox.py` | [[repos/infra/submodules/受控文件后端与路径安全/overview]] | 待深挖 |
| 6 | 异常声明式映射与降级 | `sources/infra/registry_exception_mapper.py` | [[repos/infra/submodules/异常体系与声明式映射/overview]] | 待深挖 |
| 7 | 观测上下文绑定与指标上报 | `sources/infra/observability/core.py` | [[repos/infra/submodules/可观测性与向量检索/overview]] | 待深挖 |
| 8 | 向量库写入与检索 | `sources/infra/vector/qdrant_store.py` | [[repos/infra/submodules/可观测性与向量检索/overview]] | 待深挖 |

## 排序理由

1. **1 号**：所有 `graphs` 侧插件复用的唯一入口，牵动后端、工具、中间件、模型四环，是理解全仓的钥匙。
2. **2 号**：容灾被下沉到模型适配器一处，任何上层调用都隐性经过它；改这一个点影响面覆盖全部场景。
3. **3 号**：能力扩展的装配源头，新增工具/技能/MCP 必须走这条链。
4. **4~5 号**：安全边界的实际执行点，越权行为全部在此裁决，但逻辑局部、可后补。
5. **6 号**：横切规则表，语义重要但无长调用链。
6. **7~8 号**：可观测与检索属旁路能力，失败不影响主链路。

## 尚未展开的观察

- `deepagent/middlewares/context_window.py` 的 in-task 压缩与 tool 消息裁剪共享同一份常量配置，未单独列流程（并入 1 号的分支）。
- `llm/strategies/input_sanitizers.py` 与 `sanitization_pipeline.py` 属 2 号流程的前置分支，未单列。

## 来源

`sources/infra/deepagent/runner.py:run`、`sources/infra/llm/resilient_model.py`、`sources/infra/tools/registry.py`、`sources/infra/backends/filesystem.py`、`sources/infra/backends/sandbox.py`、`sources/infra/registry_exception_mapper.py`、`sources/infra/observability/core.py`、`sources/infra/vector/qdrant_store.py`
