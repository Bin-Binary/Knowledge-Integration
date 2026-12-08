---
title: infra 已识别流程清单
type: candidate
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/runner.py
  - sources/infra/deepagent/factory.py
  - sources/infra/llm/resilient_model.py
  - sources/infra/registry_exception_mapper.py
  - sources/infra/backends/factory.py
  - sources/infra/backends/sandbox.py
  - sources/infra/tools/registry.py
confidence: medium
status: active
---

# infra 已识别流程清单
> 全量流程追踪清单。ingest 会把所有识别到的流程写入本表，并按分析顺序串行 deep-analysis；本表用于记录证据、排序依据和完成状态。

## Deep Analysis 流程清单

| 分析顺序 | 流程名称 | 入口/接口 | 触发方式 | 涉及仓库/模块 | 是否跨消息边界 | 风险等级 | 推荐原因 | 证据链 | 可达性 | confidence | 状态 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | [[repos/infra/flows/Worker装配与执行链/主干流程\|Worker 装配与执行链]] | `deepagent/runner.py:DeepAgentWorkerRunner.run()` | 上层 graphs 直接调用 | `deepagent/`（spec/factory/runner/subagents） | 否 | 高 | 包内唯一主入口，决定其余全部能力的装配顺序 | 注册/分发/实现 | target | high | 已深挖 |
| 2 | [[repos/infra/flows/模型调用容灾与降级/主干流程\|模型调用容灾与降级]] | `llm/resilient_model.py:ResilientChatModel.invoke()` | 运行时每次模型调用 | `llm/`（registry/strategies） | 否 | 高 | 决定 400 重试、备份模型切换与结构化输出修复的优先级 | 注册/分发/实现 | target | medium | 已深挖 |
| 3 | [[repos/infra/flows/异常映射与失败上下文/主干流程\|异常映射与失败上下文]] | `registry_exception_mapper.py:RegistryExceptionMapper.__call__()` | 任意层异常冒泡至运行时 | 根级 `exceptions` / `default_exception_specs` / mapper | 否 | 中 | 上层只依据 error_code 判定，映射错则误判可恢复性 | 注册/分发/实现 | target | medium | 已深挖 |
| 4 | [[repos/infra/flows/受控文件读写与路径校验/主干流程\|受控文件读写与路径校验]] | `backends/filesystem.py` + `backends/permissions.py` | 工具发起文件读写 | `backends/`（factory/filesystem/permissions/encoding_fallback） | 否 | 高 | 安全边界：越权路径与编码失败的处理口径 | 分发/实现 | target | medium | 已深挖 |
| 5 | [[repos/infra/flows/沙箱命令执行与护栏/主干流程\|沙箱命令执行与护栏]] | `backends/sandbox.py:GuardedLocalSandboxBackend.execute()` | 工具发起 shell 命令 | `backends/`（sandbox/factory） | 否 | 高 | 直接执行外部命令，超时/截断/危险命令护栏是硬风险点 | 分发/实现 | target | medium | 已深挖 |
| 6 | [[repos/infra/flows/工具聚合与注册发现/主干流程\|工具聚合与注册发现]] | `tools/registry.py:AggregatedToolRegistry.build_from_catalog()` | Worker 装配期一次性构建 | `tools/`、`skills/`、`mcp/` | 否 | 中 | 决定工具清单与名称冲突过滤，影响 LLM 可见工具集 | 注册/分发/实现 | target | medium | 已深挖 |

> 说明：`deepagent/middlewares/` 中的遥测、上下文压缩、工具参数清洗与 `observability/`、`vector/` 属于**横切能力**，其行为已在 [[repos/infra/submodules/横切治理中间件/overview|横切治理中间件]] 与 [[repos/infra/submodules/可观测性与质量治理/overview|可观测性与质量治理]] 中按职责单元描述，未单列为流程；`skills/`+`mcp/` 的加载细节归 [[repos/infra/submodules/工具与扩展注册/overview|工具与扩展注册]]。
