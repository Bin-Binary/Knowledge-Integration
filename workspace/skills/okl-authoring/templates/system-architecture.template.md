---
title: {{title}}
type: system-architecture
created: {{created}}
updated: {{updated}}
repo: global
sources: []
confidence: <!-- 填:high|medium|low -->
status: active
---

# {{title}}
> <!-- 填:整个系统在解决什么问题、由哪些子系统/仓库拼成、最关键的跨仓协作是什么,前三行让 agent 抓住系统全貌 -->

## 系统架构图
<!--
撰写指引:
- 以 mermaid 图呈现子系统/仓库之间的协作与依赖关系,节点为仓库或子系统,边标注调用/消息/数据方向
- 单仓知识库时,这里描述该系统自身的顶层架构(分层或核心组件协作),不强行画跨仓图
- 以 subgraph 分组(按子系统或部署边界),边上标注交互类型(RPC/MQ/event/共享库等)
- 示例:
  ```mermaid
  graph TD
      subgraph 接入子系统
          A[仓库A]
      end
      subgraph 核心子系统
          B[仓库B]
          C[仓库C]
      end
      A -->|RPC 下单| B
      B -->|MQ 库存事件| C
  ```
-->

## 子系统与仓库职责
<!--
撰写指引:
- 每个已 ingest 的仓/子系统一条:名称 → 一句职责概括 → 链 [[repos/{repo}/overview]]
- 让读者看清系统由哪些部分组成、各自负责什么、边界在哪
- 示例:
  - 仓库A(接入层) → 负责外部请求接入与鉴权 → [[repos/仓库A/overview]]
-->

## 跨仓交互与契约
<!--
撰写指引:
- 概述系统里的关键跨边界交互(RPC/MQ topic/event/协议消息),每个链 [[global/contracts/{契约名}]]
- 含 status:partial 的单边契约,注明对端待接合
- 单仓无跨仓交互时,本节写"当前为单仓,无跨仓契约",不留空占位
-->

## 关键端到端流程
<!--
撰写指引:
- 概述贯穿多个子系统的核心端到端流程,按业务价值择要叙述,不逐条罗列
- 每条链 [[global/use-cases/{用例名}]] 或关键 [[repos/{repo}/flows/{主题}/主干流程]]
-->

## 演进与盲区
<!--
撰写指引:
- 一句话指向 [[global/architecture/coverage]] 作为覆盖度、挖掘深度与待接合盲区的权威记录
- 系统架构的完整性由 coverage 显式表达,本页不承担完整性职责
-->
- 覆盖度、挖掘深度与待接合盲区详见 [[global/architecture/coverage]]
