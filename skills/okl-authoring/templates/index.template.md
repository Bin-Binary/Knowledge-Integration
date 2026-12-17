---
title: {{title}}
type: index
repo: global
created: {{created}}
updated: {{updated}}
sources: []
confidence: high
status: active
---

# {{title}}

## 知识库概览
<!--
撰写指引:
- 三到五句话讲清：这个知识库目前覆盖了哪个/哪些系统与业务领域，由哪些代码仓拼成，整体在解决什么问题
- 每次 ingest 后重写这段，反映最新加入的仓和业务，不是简单追加一句
- 从各仓 overview、global/domains、global/architecture 综合，不复制原文
-->

## 业务与领域地图
<!--
撰写指引:
- 用一两段叙事 + 列表描述当前库覆盖的核心业务域及其关系，每个域链到 [[global/domains/{业务域}]]
- 说清各域大致解决什么、彼此如何关联，让读者形成业务全景，而不是罗列域名
-->

## 系统与仓库
<!--
撰写指引:
- 每个已 ingest 的仓一条：仓名 [[repos/{repo}/overview]]，一句职责概括 + 当前挖掘深度（地形/子模块/流程已深挖，深度以 coverage 为准）
- 让读者知道库里有哪些系统、各自负责什么、挖到多深
-->

## 核心流程
<!--
撰写指引:
- 概述当前库里已识别/已深挖的核心业务流程，按业务价值择要叙述，不逐条罗列
- 每仓的完整流程清单链到 [[repos/{repo}/candidate-flow]]；已深挖的关键流程可直接链 [[repos/{repo}/flows/{主题}/主干流程]]
-->

## 跨边界契约
<!--
撰写指引:
- 概述当前库里已提升的跨仓/跨边界契约，说明大致有哪些交互面，每个链到 [[global/contracts/{契约名}]]
- 含 status:partial 的单边契约，注明对端待接合
-->

## 端到端用例
<!--
撰写指引:
- 概述当前库里已建的端到端用例场景，每个链到 [[global/use-cases/{用例名}]]
- 没有够格的 global 用例时本节可写"暂无跨仓端到端用例"，不留空占位
-->

## 架构与覆盖
<!--
撰写指引:
- 链 [[global/architecture/system-architecture]]（同由 global-synthesis 刷新的系统架构叙事）
- 链 [[global/architecture/coverage]] 作为覆盖度与待接合边的权威记录
-->
- 系统架构叙事详见 [[global/architecture/system-architecture]]
- 覆盖度、挖掘深度与待接合盲区详见 [[global/architecture/coverage]]
