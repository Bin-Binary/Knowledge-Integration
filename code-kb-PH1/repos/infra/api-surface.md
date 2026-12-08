---
title: infra 对外 API 面
type: api-surface
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/__init__.py
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/backends/factory.py:BackendFactory.create
  - sources/infra/llm/resilient_model.py:ResilientChatModel
  - sources/infra/observability/__init__.py:bind_observability_context
confidence: high
status: active
---

# 对外 API 面

结论先行：本仓的对外面由**五个入口**构成——装配、执行、模型包裹、后端构造、观测绑定。其余一律视为内部实现，跨仓引用即产生隐性耦合。

## 一级入口（建议跨仓使用）

| 入口 | 位置 | 用途 | 稳定性 |
|---|---|---|---|
| `DeepWorkerSpec` | `deepagent/spec.py` | 声明一个 worker | 稳定（加字段向后兼容，改语义为破坏性） |
| `build_worker` | `deepagent/factory.py` | 由 spec 编译出可执行图 | 稳定 |
| `DeepAgentWorkerRunner` | `deepagent/runner.py` | 执行一次 run | 稳定 |
| `BackendFactory.create` | `backends/factory.py` | 按 profile 造受控后端 | 稳定（profile 枚举为契约） |
| `ResilientChatModel` | `llm/resilient_model.py` | 包裹模型获得容灾 | 稳定（策略集合为扩展点） |
| 观测绑定/复位 | `observability/__init__.py` | 绑定 trace/session、复位 | 稳定 |
| 异常映射入口 | `registry_exception_mapper.py` | 任意异常 → 规格 | 稳定（error_code 只增不改） |

## 兼容门面（保留但不应新增依赖）

| 门面 | 指向 |
|---|---|
| `infra/adapters.py`（5 行） | `infra.llm.adapters` |
| `infra/deepagent_runtime.py`（15 行） | `infra.deepagent` |
| `infra/middlewares/deepagent_*.py`（3~13 行） | `infra.deepagent.middlewares` |

## 二级入口（框架内部使用，跨仓慎用）

- `tools/registry.py` 的工具发现与过滤（装配期由 `build_worker` 调用）。
- `skills/skill_loader.py`、`mcp/tool_provider.py`（能力来源适配）。
- `observability/sinks/*`（输出端，可插拔）。

## 反模式（明确不要这样用）

1. 直接 `import infra.backends.filesystem` 绕过 `BackendFactory` —— 丢掉档位约束。
2. 在业务代码里 `try/except` 具体第三方异常 —— 应走异常映射拿 error_code。
3. 直接调用 `deepagent.middlewares` 里的单个中间件 —— 顺序契约会被破坏。
4. 在门面模块（`adapters.py` / `deepagent_runtime.py`）里加逻辑 —— 双实现。

## 稳定性承诺

| 类型 | 承诺 |
|---|---|
| error_code | 只增不改；弃用保留映射 |
| profile 枚举 | 只增；新增需同步守卫规则 |
| 工具名 | 视为 API；改名需别名过渡 |
| `DeepWorkerSpec` 字段 | 加字段安全，删/改默认值为破坏性 |

## 相关页面

- 依赖方向：[[repos/infra/api-depend]]
- 约束：[[repos/infra/constraints]]
