---
title: 模型适配器
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/adapters.py
  - sources/infra/llm/
  - sources/infra/__init__.py
confidence: low
status: active
---

# 接口：模型适配器
> 对外只暴露「按模型声明构造可调用模型实例」这一组构造入口，其余为内部实现细节。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `adapters` 模型构造入口 | 函数级签名待核（deep-dive stage 补齐） | 由模型声明构造 chat 模型实例 | 模型声明（provider / model 名 / 参数）、凭据来源 | LangChain chat 模型实例（调用方持有、生命周期由调用方管理） | — |
| `adapters` 嵌入构造入口 | 函数级签名待核 | 由模型声明构造 embedding 实例 | 模型声明、维度/批大小等参数 | embedding 实例，供 `vector/` 使用 | — |
| `llm/` provider 侧适配 | 内部 provider 协议，非稳定对外面 | 拼装 provider 侧客户端参数并实例化 | provider 专属配置 | provider 客户端 | — |
| 包门面再导出 | `infra.__init__` 的公共符号 | 让上层通过包级导入取得模型构造能力 | 同构造入口 | 同构造入口 | — |

> 线程/重入约束：构造入口应为无副作用工厂语义（每次调用返回新实例），实例本身是否线程安全取决于 provider SDK；约束细节见 [[repos/infra/submodules/模型适配器/constrains]]。

## 调用方
- 本仓：[[repos/infra/submodules/韧性聊天模型包装/overview]]（在模型实例外再包韧性）
- 本仓：[[repos/infra/submodules/模型灾备切换中间件/overview]]（主备两套实例来自本单元）
- 本仓：[[repos/infra/submodules/向量存储与质量评估/overview]]（embedding 实例来源）
- 本仓：[[repos/infra/flows/请求执行流/主干流程]]（装配阶段取实例、执行阶段调用）
