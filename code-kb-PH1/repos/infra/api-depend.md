---
title: infra 依赖关系
type: api-depend
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/tools/registry.py:DEFAULT_TOOL_PACKAGES
  - sources/infra/backends/factory.py:BackendFactory.create
confidence: medium
status: active
---

# 依赖关系

结论先行：本仓对**外部**依赖极克制（LangChain/LangGraph、`deepagents`、pydantic v2、Qdrant 客户端、可选 MCP SDK），对**内部**依赖严格单向：`deepagent` → 其余子模块，其余子模块之间只允许"横切调用"，不允许反向依赖装配层。

## 外部依赖

| 依赖 | 用途 | 风险 |
|---|---|---|
| LangChain / LangGraph | 模型协议、消息、图执行 | 大版本升级会改中间件与模型签名 |
| `deepagents` | `BackendProtocol` 与中间件协议基座 | 协议变更影响 backend 与中间件两处 |
| pydantic v2 | `DeepWorkerSpec` 等结构校验 | v1/v2 语义差异（frozen、ConfigDict） |
| Qdrant 客户端 | 向量存储 | 集合 schema 与过滤语义 |
| MCP SDK（可选） | 外部工具服务 | 连接生命周期与超时 |
| 标准库 subprocess | shell 执行 | 平台差异（Windows 路径/编码） |

## 内部依赖方向

```mermaid
graph LR
    A[deepagent 装配层] --> B[llm 模型容灾]
    A --> C[tools/skills/mcp 能力来源]
    A --> D[middlewares 横切链]
    A --> E[backends 执行底座]
    D --> E
    C --> E
    B --> F[exceptions 贯穿]
    D --> F
    C --> F
    E --> F
    A --> G[observability 埋点]
```

规则：

1. **装配层可依赖所有子模块**；子模块**不得**依赖装配层（否则形成环）。
2. `backends` 是最底层，不得依赖 `tools`/`llm`。
3. `exceptions` 与 `observability` 是被任意层引用的横切模块，自身不依赖任何内部模块（观测除外）。
4. `middlewares` 可依赖 `backends`（复用守卫），但 `backends` 不得依赖 `middlewares`。

## 违反依赖的典型症状

| 症状 | 说明 |
|---|---|
| import 循环 | 常在 `middlewares ⇄ backends` 或 `tools ⇄ deepagent` 出现 |
| 门面被加逻辑 | 两处实现，行为分叉 |
| 子模块直接 new 模型客户端 | 绕过容灾与观测，无法统计 |

## 跨仓依赖（待接合）

本仓被上层 `graphs` / `components` 依赖，本轮未 ingest 这些仓，相关边记录在 [[global/architecture/coverage]] 中，状态为未接合。

## 相关页面

- 对外面：[[repos/infra/api-surface]]
- 分层规则：[[repos/infra/architecture]]
