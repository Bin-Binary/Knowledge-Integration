---
title: 横切治理中间件
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/middlewares/deepagent_bridge.py
  - sources/infra/middlewares/context_window.py
  - sources/infra/middlewares/telemetry.py
  - sources/infra/middlewares/tool_sanitizer.py
  - sources/infra/observability.py
confidence: medium
status: active
depends-on:
  - infra/子智能体装配与中间件链
  - infra/运行时工厂与执行器
  - infra/可观测性基础设施
---

# infra / 横切治理中间件 子模块概览
> 与业务无关但每次调用都要经过的治理层：协议桥接（deepagent_bridge）、上下文窗口治理（context_window）、遥测打点（telemetry）、工具入参清洗（tool_sanitizer）。四者按装配期清单顺序组成洋葱链。

## 模块定义

横切治理中间件负责实现 `infra` 中「在模型请求与工具调用的通用路径上实施统一治理」的职责：桥接第三方 agent 框架与内部中间件协议、约束历史消息窗口、上报执行遥测与状态、对工具调用入参做清洗与脱敏。

## 子模块上下文

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 横切治理中间件"]
    Self -->|中间件实例清单| Sub["子智能体装配与中间件链"]
    Self -->|轮次内拦截| Run["运行时工厂与执行器"]
    Self -->|contextvars / 遥测| Obs["可观测性基础设施"]
    Fail["模型灾备切换中间件"] -->|同层洋葱| Self
    Heal["JSON 容错修复中间件"] -->|同层洋葱| Self
```

- 所属仓：[[repos/infra/overview]]（`middlewares/` 能力域）。
- 仓库级逻辑视图：[[repos/infra/architecture]]。
- 同层兄弟（第 1 组主题）：[[repos/infra/submodules/模型灾备切换中间件/overview]]、[[repos/infra/submodules/JSON容错修复中间件/overview]]；本子模块只覆盖治理类中间件。

## 模块职责与组织

```mermaid
graph TD
    Bridge["deepagent_bridge: 第三方协议 ↔ 内部中间件协议"] --> Ctx["context_window: 历史滑窗折叠 / 上下文预算"]
    Ctx --> Tel["telemetry: trace/session 打点与状态上报"]
    Tel --> San["tool_sanitizer: 工具入参清洗 / 保留字段剔除"]
    San --> Call["下游: 模型调用 / 工具执行"]
```

> 上图给出**相对次序假设**（桥接最外层、清洗最内层）；精确顺序由装配清单决定，未逐行核对，标低置信度。

## 名词解释

- **中间件洋葱链**：请求逐层进入、响应逐层返回的有序拦截链。
- `deepagent_bridge`：把 `deepagents` 中间件协议与仓内自定义中间件协议相互转换的桥。
- `context_window`：消息窗口治理，超窗时折叠早期内容。
- `telemetry`：打点与状态上报，依赖 `observability` 的 `contextvars` 上下文。
- `tool_sanitizer`：工具调用入参的清洗/脱敏，防止敏感字段或非法字段下传。

## 职责边界

**负责：**
- 协议桥接与中间件顺序消费。
- 上下文窗口折叠与预算控制。
- 遥测打点、状态事件上报。
- 工具入参清洗与脱敏。

**不负责：**
- 中间件链的组装与顺序决定（归 [[repos/infra/submodules/子智能体装配与中间件链/overview]]，置信度:高）。
- 模型灾备与重试策略（归 [[repos/infra/submodules/模型灾备切换中间件/overview]]，置信度:高）。
- 日志后端与 `contextvars` 机制本体（归第 3 组「可观测性基础设施」 `observability.py`，置信度:高）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| 第三方 `deepagents` / `langchain` 中间件协议 | 中间件接口契约 | [[repos/infra/api-depend]] |
| 仓内 `observability.py` | `contextvars`、脱敏、`log_execution`、`emit_component_status` | [[repos/infra/architecture]] |

## 相关流程

- 候选流程「请求执行流」中的中间件拦截段：见 [[repos/infra/candidate-flow]]。
