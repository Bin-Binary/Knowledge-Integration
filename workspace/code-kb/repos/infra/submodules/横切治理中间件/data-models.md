---
title: 横切治理中间件 · 数据结构
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/middlewares/context_window.py
  - sources/infra/middlewares/telemetry.py
  - sources/infra/middlewares/tool_sanitizer.py
  - sources/infra/observability.py
confidence: medium
status: active
---

# 数据结构：横切治理中间件

## 核心结构

| 结构 | 定义位置 | 作用 |
|---|---|---|
| 中间件实例（四个类） | `middlewares/*.py` | 拦截单元，按清单顺序串联 |
| 消息序列（langchain messages） | `context_window.py` 处理对象 | 折叠/裁剪的输入输出 |
| 工具调用请求 | `tool_sanitizer.py` 处理对象 | 参数清洗对象 |
| 遥测上下文（`trace_id` / `session_id` / component status） | `observability.py` | 打点与状态上报的载体 |
| 窗口参数（预算 / 保留策略） | `context_window.py` | 折叠阈值 |

## 上下文传播

```mermaid
flowchart LR
    A["run() 绑定 trace_id/session_id(contextvars)"] --> B["deepagent_bridge 转换协议"]
    B --> C["context_window 折叠消息"]
    C --> D["telemetry 打点"]
    D --> E["tool_sanitizer 清洗入参"]
    E --> F["模型/工具调用"]
    F -.响应反向穿链.-> A
```

## 关键形态

| 维度 | 说明 | 置信度 |
|---|---|---|
| 消息窗口 | 折叠保留系统指令与最新轮次 | 中 |
| 遥测字段 | trace/session/组件状态，落日志前脱敏 | 中 |
| 清洗结果 | 参数被剔除时保留可追溯原因 | 中 |
| 中间件状态 | 无实例级可变状态 | 低 |

## 约束与风险

- 折叠后的消息序列即模型可见历史，属**行为可观测契约**，策略变更需回归。
- 遥测字段命名与 `observability` 脱敏规则强绑定，改字段需同步脱敏白名单。
- 具体字段集合未逐行核对，标 `confidence: medium`，待 deep-dive stage 回写。
