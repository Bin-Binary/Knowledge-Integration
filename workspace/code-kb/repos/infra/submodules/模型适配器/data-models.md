---
title: 模型适配器
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/adapters.py
  - sources/infra/deepagent/spec.py
  - sources/infra/llm/
confidence: low
status: active
---

# 数据模型：模型适配器
> 本单元**不定义新持久化结构**；它在两种形态之间做转换：上层的「模型声明」与下层的「provider 客户端配置」。
> 因此数据模型页记录的是转换侧的输入/输出契约，而非落盘 schema。

## 数据模型清单
| 模型 | 性质 | 定义位置 | 用途 |
|---|---|---|---|
| 模型声明 | 输入契约（运行时配置对象的一部分） | `deepagent/spec.py`（`DeepWorkerSpec` 相关字段） | 描述用哪个 provider / 哪个 model / 什么参数 |
| provider 客户端配置 | 内部中间结构 | `llm/` | provider SDK 实际消费的参数集合 |
| chat / embedding 实例 | 输出契约（不透明对象） | provider SDK | 上层直接调用 |

## 结构定义
> 字段级定义待 deep-dive stage 从 `deepagent/spec.py` 回填；本页先固定「声明 → 客户端配置 → 实例」三段式。

```text
模型声明（provider、model、超时、凭据来源、采样参数）
        │  适配器读取
        ▼
provider 客户端配置（provider 专属字段名）
        │  SDK 构造
        ▼
chat / embedding 实例（不透明，交由上层包装）
```

## 字段说明
| 字段（逻辑名） | 语义 | 约束 |
|---|---|---|
| provider | 模型服务提供方标识 | 必须可判定，未知值构造期失败 |
| model | 模型名称/版本 | 必须非空，随 provider 语义变化 |
| 超时 | 单次调用时间预算 | 应小于上层整体执行预算 |
| 凭据 | 鉴权信息 | 仅来自声明或环境，不得落盘 |

## 生命周期
- 声明在装配期生成，随 `DeepWorkerSpec` 冻结而不再变化。
- 实例在装配期创建一次，随运行时对象存活；执行期多次复用。
- 本单元不持有跨请求状态，故**无对象状态机**，不设 `state-transition.md`。
