---
title: infra 已识别流程清单
type: candidate
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources: []
confidence: medium
status: active
---

# infra 已识别流程清单

> 全量流程追踪清单。每个流程一行，状态为「已深挖」的必须存在对应 `flows/{topic}/` 六件套目录。首批深挖聚焦三条最高频执行链；其余流程已识别但**尚未深挖**，属首版广度覆盖的已知盲区（同时登记在 [[global/architecture/coverage]]）。

| 流程 | 触发场景 | 入口符号 | 流程页 | 状态 |
|---|---|---|---|---|
| LLM 调用容灾链 | 一次 chat/工具调用/结构化输出失败后如何恢复 | `ResilientChatModel._agenerate()` | [[repos/infra/flows/llm调用容灾链/主干流程]] | 已深挖 |
| Worker 构建与中间件装配 | 从声明到可执行 DeepAgent 图 | `DeepAgentRuntimeFactory.build_worker()` | [[repos/infra/flows/worker构建与中间件装配/主干流程]] | 已深挖 |
| 受控文件与命令执行 | 文件读写/检索/Shell 落地前的守卫判定 | `WorkspacePathGuard` / `GuardedLocalSandboxBackend.execute()` | [[repos/infra/flows/受控文件与命令执行/主干流程]] | 已深挖 |
| 异常映射与失败语义归集 | 任意第三方异常 → `FailureContext` | `RegistryExceptionMapper.__call__()` | — | 待深挖 |
| 输入净化与两级质量评估 | 脏文本上送前清洗、信息条目打分 | `InputSanitizationPipeline.sanitize()` / `TwoStageQualityEvaluator.evaluate()` | — | 待深挖 |
| 工具自发现与注册 | 编译期把 provider 工具注入 worker | `ToolProviderCatalog`（`tools/registry.py`） | — | 待深挖 |
| MCP 客户端接入与工具转换 | 连接 MCP server 并转 LangChain 工具 | `McpClientManager` / `McpToolProvider` | — | 待深挖 |
| 技能目录解析与授权 | 按 agent 取技能目录、越权拦截 | `SkillCatalog.get_skill_dirs_for_agent()` | — | 待深挖 |
| 遥测绑定与执行日志 | 组件状态上报、耗时与熵指标 | `bind_observability_context()` / `log_execution` | — | 待深挖 |
| 向量写入与检索 | 文档嵌入入库与相似检索 | `LocalEmbedder` / `QdrantVectorStore` | — | 待深挖 |

## 候选识别依据

- 入口来自 `__init__.py` 的 25 项公共导出与各子模块 `__all__`，据此反推「被上层直接驱动的执行链」。
- 三条已深挖流程覆盖了基础设施包被业务调用的**最高频三条路径**（模型调用、Agent 装配、宿主访问）；其余六条属能力型流程，调用频次低于上述三条但同样是主链，故保留在清单中作为下一轮 deep-dive 输入。

## 关联

- 仓总览：[[repos/infra/overview]]；架构分层：[[repos/infra/architecture]]
- 覆盖与盲区：[[global/architecture/coverage]]
