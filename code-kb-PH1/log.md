---
title: 知识库变更日志
type: log
repo: global
created: 2026-12-09
updated: 2026-12-09
sources: []
confidence: high
status: active
---

# 知识库变更日志

## 2026-12-08 · 首次 ingest（sources/infra）
- 建立 `repos/infra/` 地形页：`overview`、`architecture`，以及 9 类仓级页（api-surface / api-depend / data-models / specifications / constraints / resource-analysis / human-interfaces / glossary / candidate-flow）。
- 7 个子模块各落 6 页（overview / api-both / feature-coupling / state-transition / constrains / data-models），共 42 页。
- 深挖 1 条流程 `flows/DeepAgent端到端执行流程/`（主干流程 / 调用树 / 分支主题 / 数据结构 / 跨边界数据流 / 自查报告）。
- 3 篇用例页。
- 遗留：`global/` 层与工作区 `index.md`、`log.md` 未产出；2 条候选流程未深挖。

## 2026-12-09 · 健康度校验（okl-lint）与修复
- 结构缺口补齐：新建 `index.md`（导览）、`log.md`（本页）、`global/architecture/coverage.md`（覆盖度/待接合边/盲区）、`global/contracts/{工具调用协议, LLMProvider协议, 技能装载协议}.md`（均 `status: partial`，consumer 端待 ingest）。
- Frontmatter 修复：`candidate-flow.md` 的 `type` 由 `candidate-flow` 改为 `candidate`；`data-models.md` 的 `type` 由 `data-models` 改为 `data-model`；`overview.md` 原非法 `depends-on: - protocol`（层名非仓/子模块）改为 `depends-on: []`。
- 补 `sources`：`overview`、`architecture`、`candidate-flow`、`flows/DeepAgent端到端执行流程/自查报告`（原为空数组）各补 2~4 条已验证的 `path:func()`。
- 失效证据修正：`submodules/横切中间件链/feature-coupling.md` 的 `sources/infra/middlewares/deepagent_middlewares.py`（文件不存在）改为真实存在的 `deepagent/middlewares/tool_sanitizer.py`。
- 断链修正：`architecture.md` 指向 `flows/.../overview`（不存在）的链改指 `主干流程`；`submodules/DeepAgent运行时装配/overview.md` 用例链接由 `构建DeepAgentWorker` 修正为 `构建并运行DeepAgentWorker`；4+1 条指向未深挖流程 `主干流程` 的链改为纯文本「（待深挖）」并保留 `candidate-flow` 入口。
- 孤儿页治理：7 个 submodule `overview` 增补 5 个成员页 wikilink；`index.md` 建立全库导航，消除大部分零入链页面。
- 影响边补齐：7 个 submodule `overview` 增补 `depends-on`；6 个 flow 页增补 `domain: [运行时执行]`。
- 未修复（明确记录为遗留）：模板 section 命名与 `templates/*` 骨架不一致（多数页为 `warning`）；两条候选流程的 `flows/` 目录仍缺；`protocols` 包与上层 `graphs`/`components` 未 ingest，3 份契约停留 `partial`。
