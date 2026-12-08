---
title: 工程覆盖记录
type: coverage
created: 2026-12-09
updated: 2026-12-09
repo: global
sources: []
confidence: high
status: active
---

# 工程覆盖记录
> 当前知识库挖到哪、哪里还没接上、哪里是盲区。做跨子系统/多仓影响分析前先读本页。

## 覆盖度表
| 仓 | 页数 | 挖掘深度 | 覆盖范围 | 最后更新 |
|---|---|---|---|---|
| infra | 62 | 流程已深挖 / 子模块已解析 | 7 子模块六件套 + 1 条流程六件套 + 9 类仓级页 + 3 用例 | 2026-12-09 |
| graphs | — | 未 ingest | — | — |
| components | — | 未 ingest | — | — |

## 待接合边
| 契约 | 已知一端（本库） | 缺失一端（未 ingest） | 当前 status | 补齐动作 |
|---|---|---|---|---|
| [[global/contracts/工具调用协议]] | producer = infra（`tools/registry.py`） | consumer = graphs/components 调用点 | partial | ingest 上层仓后回填 consumer 并翻 `active` |
| [[global/contracts/LLMProvider协议]] | producer = infra（`llm/resilient_model.py`） | consumer = 上层 `create_agent(model=...)` 调用点 | partial | 同上 |
| [[global/contracts/技能装载协议]] | producer = infra（`skills/skill_loader.py`） | consumer = `protocols` 包 `SkillCatalogProtocol` 定义方 + 上层调用点 | partial | ingest `protocols`/上层仓后回填 |

## 已知盲区
- `deepagents` / LangGraph 框架内部调度（图构建后谁先跑、中间件真实注入顺序）：仅有注册表与调用关系推断，无运行时证据。
- MCP 服务端行为：只覆盖客户端管理器与工具桥接，服务端实现不在任何已 ingest 仓。
- 上层 `graphs`/`components` 与本层的真实接线：全部依赖关系为本库单向推断。
- 观测产物消费方：`observability` 产出的结构与 sink 落地位置未在源码中验证。

## 未深挖流程
见 [[repos/infra/candidate-flow]]：LLM 容灾自愈流程、工具技能与 MCP 装载流程均处「待深挖」，本库暂无对应 `flows/` 目录。
