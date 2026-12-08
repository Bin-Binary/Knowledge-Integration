---
title: DeepAgent 运行时装配 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/factory.py:build_worker
  - sources/infra/deepagent/runner.py:DeepAgentWorkerRunner.run
confidence: medium
status: active
---

# 状态迁移规则

结论先行：本子模块有两个生命周期需要分开看——**图构建生命周期**（一次性，装配期）与**单次执行生命周期**（run 期）。两者状态互不共享，图可缓存复用而 run 状态每次重建。

## 生命周期 A：图构建

| 状态 | 语义 | 产出 |
|---|---|---|
| `SPEC` | 拿到冻结的 `DeepWorkerSpec` | 校验通过的规格 |
| `BACKEND_READY` | 按 profile 装配 backend | 受控后端实例 |
| `MODEL_READY` | 解析模型并包裹容灾 | chat model 实例 |
| `TOOLS_READY` | 聚合工具、应用过滤与子智能体白名单 | 工具集 |
| `MIDDLEWARE_READY` | 按注册表顺序挂载中间件 | 中间件链 |
| `GRAPH_READY`（终态） | LangGraph 图编译完成并进入缓存 | 可执行图 |

```mermaid
stateDiagram-v2
    [*] --> SPEC
    SPEC --> BACKEND_READY: 装配 backend
    BACKEND_READY --> MODEL_READY: 解析模型
    MODEL_READY --> TOOLS_READY: 聚合工具
    TOOLS_READY --> MIDDLEWARE_READY: 挂载中间件
    MIDDLEWARE_READY --> GRAPH_READY: 编译并缓存
    SPEC --> FAILED: 规格非法
    BACKEND_READY --> FAILED: 根目录不可用
    MODEL_READY --> FAILED: 模型无法解析
    FAILED --> [*]
    GRAPH_READY --> [*]
```

规则：任一阶段失败即进入 `FAILED` 终态并抛异常；不允许"跳过某阶段继续编译"，因为缺模型的图只会在 run 期以更难诊断的方式崩。

## 生命周期 B：单次执行

| 状态 | 语义 | 触发 |
|---|---|---|
| `IDLE` | runner 持有图，未执行 | 装配完成 |
| `RUNNING` | 进入 LangGraph 执行，中间件链生效 | `run` 被调用 |
| `TOOL_WAIT` | agent 等待工具返回（含 shell/文件/外部工具） | 模型发起工具调用 |
| `COMPACTING` | 触发上下文压缩（如开启 in-task compaction） | 消息数/长度超阈值 |
| `COMPLETED`（终态） | 产出最终消息与中间件摘要 | 正常结束 |
| `FAILED`（终态） | 执行期错误被收敛为结构化失败 | 异常/超限/中止 |

## 迁移规则

- `RUNNING ⇄ TOOL_WAIT` 可多轮往复，轮次受工具体与子智能体轮次上限约束。
- `RUNNING → COMPACTING → RUNNING` 是无损（尽量）压缩回路；压缩失败不中止执行，退化为保留原文继续。
- 终态唯一：进入 `COMPLETED` 或 `FAILED` 后图状态丢弃，下一次 run 从 `IDLE` 重新初始化。
- **图缓存不随 run 状态变化**：run 结束不使缓存失效，只有 spec 变化才应重建。

## 与外部状态的关系

- 会话级状态（多轮对话）不在本模块，属于上层 graph；本模块只保证单次 run 内状态自洽。
- 观测上下文（trace/session）在 run 期间绑定，run 结束需复位，见 [[repos/infra/submodules/可观测性与向量检索/state-transition]]。
