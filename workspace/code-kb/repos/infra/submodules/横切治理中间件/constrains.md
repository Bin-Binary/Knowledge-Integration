---
title: 横切治理中间件 · 设计约束
type: submodule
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
---

# 设计约束：横切治理中间件

## 硬约束

1. **透传不改语义**：治理中间件不得篡改业务语义（除窗口折叠与入参清洗这两个显式职责），未命中的请求必须原样透传。
2. **无实例级可变状态**：同一 worker 内中间件可能被并发经过，禁止写入 self 上的可变字段。
3. **脱敏先于落盘**：遥测/日志输出前必须经 `observability` 的脱敏，禁止原始敏感字段入日志。
4. **窗口折叠不丢终止语义**：折叠只能压缩早期内容，系统指令与最新轮次必须保留。
5. **清洗可逆可解释**：被剔除的字段应在错误/日志中可追溯，避免静默丢参导致工具行为异常。

## 设计原则

- **单一职责单类**：桥接、窗口、遥测、清洗各自独立成类，禁止一个中间件兼任多职责。
- **依赖注入**：所需上下文（trace、脱敏器）由外部注入，不自行创建全局单例（低置信度：据 `contextvars` 模式推断）。
- **失败不阻断**：遥测类副作用失败应降级为告警而非中断主流程。

## 错误处理

- 清洗导致的参数缺失应给出可读原因，交由模型或上游修正。
- 遥测失败吞并为告警日志，主流程继续。
- 协议桥接失败（协议不兼容）属装配/编程错误，应早失败并指明中间件。

## 隐式约定

- 中间件顺序由 `DeepWorkerSpec` 清单表达，本子模块**不自我排序**；调整顺序属行为变更，需回归。
- 与 [[repos/infra/submodules/模型灾备切换中间件/overview]]、[[repos/infra/submodules/JSON容错修复中间件/overview]] 共享同一洋葱链，插入位置影响拦截优先级。
