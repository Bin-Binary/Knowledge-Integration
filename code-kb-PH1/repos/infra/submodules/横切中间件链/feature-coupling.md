---
title: 横切中间件链 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/registry.py
  - sources/infra/deepagent/middlewares/bridge.py
  - sources/infra/deepagent/middlewares/context_window.py
  - sources/infra/deepagent/middlewares/tool_sanitizer.py
confidence: medium
status: active
---

# 特性耦合

结论先行：中间件是全仓"最容易被顺手改坏"的地方——它同时耦合装配开关、后端守卫、观测上下文和模型上下文预算。本页给出四组必须同时验证的耦合。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 变更风险 | 同步验证点 |
|---|---|---|---|
| spec 开关 | 开关决定中间件是否入链 | 中 | 关掉后行为须退回"无该能力"而非报错 |
| 后端守卫 | 桥接层复用 `WorkspacePathGuard` 的裁决语义 | 高 | 拒绝原因与后端一致，不能出现两套判定 |
| 上下文窗口 | 裁剪阈值与模型窗口强相关 | 高 | 换模型必须重估阈值 |
| 观测上下文 | 遥测钩子依赖 `bind_observability_context` 生效 | 中 | 未绑定上下文时上报应静默降级 |
| 门面文件 | `infra/middlewares/*.py` 转导出新实现 | 低 | import 路径与符号名保持一致 |

## 强耦合详解

1. **准入桥 ⇄ 守卫规则表**：桥接层只做"调用裁决 + 转文本"，规则本身在 `backends/permissions.py`。一旦有人在桥里加判断，就会出现两套安全策略，属高危。
2. **上下文裁剪 ⇄ 工具返回体量**：`compact_tool_messages` 假设工具输出可能极大（shell 上限 24000 字符）。若调小后端输出上限，裁剪阈值也应同步下调，否则裁剪形同虚设。
3. **遥测 ⇄ 上下文窗口**：埋点统计 token 规模，若在裁剪前埋点会虚高、裁剪后埋点才是真实输入。顺序错位导致指标不可用。
4. **洗白 ⇄ 提示词**：`normalize_to_virtual_path` 让模型看到虚拟路径；prompt 里若写死物理路径，模型回传的路径会被再次归一，形成"改不到"的错觉。

## 反向依赖

- 依赖 [[repos/infra/submodules/受控文件后端与路径安全/overview]] 提供裁决与路径归一基准。
- 依赖 [[repos/infra/submodules/异常体系与声明式映射/overview]] 把中间件拦截的失败映射为标准 error_code。
- 被 [[repos/infra/flows/DeepAgent端到端执行流程/主干流程]] 全面覆盖，改本模块必须回归该流程。
