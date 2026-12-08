---
title: infra 系统架构叙事
type: system-architecture
created: 2026-12-08
updated: 2026-12-08
repo: global
sources:
  - sources/infra/SPEC.md
  - sources/infra/README.md
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
  - sources/infra/llm/resilient_model.py
  - sources/infra/backends/factory.py:BackendFactory.create()
confidence: medium
status: active
---

# infra 系统架构叙事

> 一句话：infra 把「一个 Agent 能干什么」压缩成三份可校验的规格——**装配规格**（`DeepWorkerSpec`）、**能力规格**（Backend + ToolProvider）、**失败规格**（ExceptionMappingSpec）；运行时只是把这三份规格拼成一张图并守住边界。读懂本页可判断任意改动落在哪一层、会不会击穿不变量。

## 分层与依赖方向

```mermaid
graph TD
    subgraph 上层[上层业务（未 ingest）]
        G[graphs 编排层]
        C[components 组件层]
    end
    subgraph INFRA[infra 基础设施层]
        R[deepagent 运行时装配]
        MW[deepagent/middlewares 横切管道]
        L[llm 适配与容灾]
        B[backends 受控执行]
        T[tools/skills/mcp 能力供给]
        E[exceptions 异常映射]
        O[observability 质量治理]
    end
    subgraph 外部[外部依赖]
        GW[LLM 网关/模型服务]
        FS[本地文件系统/shell]
        QD[Qdrant]
        MC[MCP server]
    end
    G -->|use| R
    C -->|use| R
    R -->|use| MW
    R -->|use| B
    R -->|use| T
    MW -->|use| L
    L -->|use| GW
    B -->|use| FS
    T -->|use| MC
    O -.->|observe| R
    E -.->|classify| MW
    T -.->|use| QD
```

依赖方向严格自上而下，**infra 不 import 上层任何模块**；跨层通信只经规格与协议（`ClassifiableErrorProtocol`、Tool 对象、`DeepWorkerSpec`）。这是 SPEC 中「四层隔离（graphs / components / infra / protocol）」的落地形态。

## 关键不变量

1. **能力必须显式声明**：Agent 能读哪些目录、能不能跑 shell、有哪些工具，全部由 `DeepWorkerSpec` + `BackendProfile` 决定，没有隐式默认（未知 profile 直接 `ValueError`）。
2. **所有路径先过守卫**：文件与 shell 的入参路径都经 `WorkspacePathGuard` 三级校验，护栏不可绕过；拦截后抛 `PermissionError` 而非静默放过。
3. **失败必须可判读**：任何抛出到上层的异常最终带点分 `error_code`；中断类异常（`GraphInterrupt`）例外放行，映射幂等。
4. **管道顺序即语义**：`DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER = ("guard","telemetry","context_window","tool_sanitizer")` 决定洋葱包裹次序，顺序变更等于行为变更。
5. **降级而非崩溃**：模型侧走「清洗 → 400 重试 → 主备切换 → 输出修复」，沙箱侧用超时（60s）+ 输出截断（24000 字符）+ 退出码 124 表达异常，均以结构化状态返回。

## 核心流程如何串成一个系统

一次受控任务的完整生命周期是六条流程的串联：[[repos/infra/flows/Worker装配与执行链/主干流程]] 决定「图长什么样」→ [[repos/infra/flows/工具聚合与注册发现/主干流程]] 决定「Agent 手里有什么」→ 执行期进入 [[repos/infra/flows/模型调用容灾与降级/主干流程]] 与 [[repos/infra/flows/受控文件读写与路径校验/主干流程]] / [[repos/infra/flows/沙箱命令执行与护栏/主干流程]] 两条能力通道 → 任何一步失败汇入 [[repos/infra/flows/异常映射与失败上下文/主干流程]] 收口。装配、执行、失败三条线是主线，能力通道是分支。

## 演进与风险

- **存量兼容层**：根级 `middlewares/deepagent_*.py` 与 `deepagent_runtime.py` 是转发门面，形成「双入口」；长期应单向收敛，否则影响分析会漏边。
- **重试放大**：容灾策略存在多段（400 重试 + 主备切换）叠加，故障期会放大下游 QPS，需与网关限流联合评估。
- **证据缺口**：`FailureContext` 定义未定位、无打包元数据、无测试，见 [[global/architecture/coverage]]。
- 读这一层时优先看契约再看实现：[[global/contracts/DeepWorkerSpec装配契约]]、[[global/contracts/工具供给契约]]、[[global/contracts/失败上下文契约]]。
