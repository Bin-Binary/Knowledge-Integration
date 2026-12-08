---
title: 工程覆盖记录
type: coverage
created: 2026-12-08
updated: 2026-12-08
repo: global
sources: []
confidence: high
status: active
---

# 工程覆盖记录

> 当前知识库挖到哪、哪里还没接上、哪里是盲区。做跨子系统/跨仓判断前先读本页，避免把「未挖」当「不存在」。

## 已覆盖仓库

| 仓库 | 语言 | 首次摄入 | 深挖程度 | 入口页 |
|---|---|---|---|---|
| `sources/infra` | Python | 2026-12-08 | 地形扫描 + 6 子模块六件套 + 3 流程深挖 | [[repos/infra/overview]] |

> 本工作区 `sources/` 下当前仅此一个代码仓，故覆盖记录只有一行；后续新增仓请追加而不改写本表。

## 已覆盖子模块（infra）

| 子模块 | 六件套完整性 | 覆盖源码 |
|---|---|---|
| [[repos/infra/submodules/deepagent运行时/overview]] | overview / api-both / feature-coupling / constrains / data-models / state-transition | `deepagent/`、`middlewares/`、`deepagent_runtime.py` |
| [[repos/infra/submodules/llm容灾适配/overview]] | 5 件（无 state-transition） | `llm/`、`adapters.py` |
| [[repos/infra/submodules/受控后端与沙箱/overview]] | 5 件 | `backends/` |
| [[repos/infra/submodules/工具与扩展接入/overview]] | 5 件 | `tools/`、`mcp/`、`skills/` |
| [[repos/infra/submodules/可观测性与向量存储/overview]] | 5 件 | `observability/`、`vector/` |
| [[repos/infra/submodules/异常映射与净化质量/overview]] | 5 件 | 顶层 5 个横切文件 |

## 已深挖流程

- [[repos/infra/flows/llm调用容灾链/主干流程]]（六件套齐）
- [[repos/infra/flows/worker构建与中间件装配/主干流程]]（六件套齐）
- [[repos/infra/flows/受控文件与命令执行/主干流程]]（六件套齐）

## 待接合的边（单向或缺失）

| 边 | 现状 | 影响 |
|---|---|---|
| `llm` 策略层 → `observability` | 仅 `logger.warning("[Resilience:...]")` 文本日志，**无结构化指标** | 无法回答「上次切换备用模型几次」；[[repos/infra/flows/llm调用容灾链/跨边界数据流]] 已标注 |
| `FailureContext` / `ClassifiableErrorProtocol` → `schemas/recovery`、`protocols/recovery` | 类型定义不在本仓，子模块页声明为外部依赖，**未取证** | 异常映射的字段全集只能标 `medium` |
| `skills` 授权失败异常 → `exceptions.AgentBusinessError` 子类 | 由子模块页声明，未逐行取证继承关系 | 影响「技能越权」链路的错误码归属 |
| `vector` ← `llm` 嵌入模型 | 子模块页称复用 LLM 适配，未取证调用点 | 影响向量质量问题的归因 |

## 盲区 / 未覆盖

- **构建与打包**：仓内无 `pyproject.toml`/`setup.py`/`requirements*.txt`，依赖版本、Python 约束、包名与入口脚本**均无据**。见 [[repos/infra/specifications]]。
- **测试与 CI**：无 `tests/`、无 CI 配置；所有行为结论均来自源码静态阅读，无运行验证。
- **未深挖流程 6 条**：异常映射归集、净化与两级评估、工具自发现、MCP 接入、技能授权、遥测绑定、向量写入检索（清单见 [[repos/infra/candidate-flow]]，状态列＝待深挖）。
- **不适用页型**：`resource-analysis`（无构建产物/无部署画像）、`human-interfaces`（库包无 CLI/HTTP 入口）未生成——这是**判定不适用**而非遗漏。
- **外部消费方**：谁 import `infra`、以何顺序装配，本工作区无对应上层仓，跨仓边全部悬空。

## sources 书写约定

本库各页 `sources` 存在两种等价前缀：`llm/...`（仓内相对）与 `infra/llm/...`（带仓名）；`api-surface.md` 曾误用物理路径前缀 `sources/infra/...`，已修正为仓内相对形式。检索时请同时尝试两种前缀。

## 关联

- 全库导览：[[index]]
- 系统级叙事：[[global/architecture/system-architecture]]
- 仓级清单：[[repos/infra/candidate-flow]]
