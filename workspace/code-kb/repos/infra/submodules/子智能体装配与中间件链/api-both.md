---
title: 子智能体装配与中间件链 · 接口
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/subagents.py
  - sources/infra/middlewares/deepagent_bridge.py
confidence: medium
status: active
---

# 接口：子智能体装配与中间件链
> 对外提供「渲染提示词、组装中间件链、裁剪工具集」三类装配函数。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `deepagent/subagents.py` 子智能体构造入口 | Python 函数 | 依据 spec 与工具集构造子智能体定义 | spec、agent 名、工具集、技能集 | 子智能体定义（供 `create_deep_agent()`） | [[repos/infra/api-surface]] |
| AGENTS.md 占位符渲染 | Python 函数/字符串模板替换 | 将模板占位符替换为动态内容 | 模板文本、渲染上下文 | 渲染后指令文本 | — |
| 中间件链组装 | Python 列表构造 | 按 spec 中间件清单顺序生成洋葱链 | 中间件清单、依赖实例 | 有序中间件列表 | — |
| `deepagent_bridge` | 中间件类 | 衔接 deepagents 与自定义中间件协议 | 请求上下文 | 协议对象 | [[repos/infra/api-depend]] |

## 调用方

- 装配侧：[[repos/infra/submodules/运行时工厂与执行器/overview]]（`DeepAgentRuntimeFactory.build_worker()`）
- 间接依赖：[[repos/infra/submodules/横切治理中间件/overview]]（提供被组装的中间件实现）
- 仓外：宿主应用经 [[repos/infra/overview]] 门面触达，无直连
