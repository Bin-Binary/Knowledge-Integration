---
title: 模型灾备切换中间件
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/deepagent/middlewares/
  - sources/infra/deepagent/factory.py:DeepAgentRuntimeFactory.build_worker()
confidence: low
status: active
---

# 接口：模型灾备切换中间件
> 对外不以普通函数暴露能力，而是以**中间件协议**（环绕调用的 hook）接入运行时；对外可见面是「构造 + 装配时挂载」。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| 中间件构造 | 类构造器，签名待核 | 生成中间件实例并绑定主/备模型 | 主模型实例、备用模型实例（可缺省）、重发次数上限 | 中间件实例 | — |
| 中间件 hook | 遵循 LangChain / DeepAgents 中间件协议（环绕模型调用） | 包裹一次 LLM 调用，失败时重发或换模型 | 模型请求（消息序列、调用参数）、下游 handler | 模型响应，或向上抛出异常 | — |
| 装配期挂载 | 由 `DeepAgentRuntimeFactory.build_worker()` 组装进中间件洋葱 | 决定本层在链中的位置 | 中间件链列表 | 新的中间件链 | — |

> 重入约束：中间件实例在一次请求内可被多次调用（多 LLM 轮次），**必须无跨请求可变全局状态**；重发计数需按调用重置，不得累计到下一次用户请求。细节见 [[repos/infra/submodules/模型灾备切换中间件/constrains]]。

## 调用方
- 本仓：[[repos/infra/submodules/运行时工厂与执行器/overview]]（装配期挂载）
- 本仓：[[repos/infra/flows/模型容灾与异常标准化流/主干流程]]（运行期触发其处置逻辑）
- 本仓：[[repos/infra/flows/请求执行流/主干流程]]（每个 LLM 轮次经过本层）
