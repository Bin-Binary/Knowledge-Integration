---
title: 横切中间件链 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/registry.py:MiddlewareBuildContext
  - sources/infra/deepagent/middlewares/tool_sanitizer.py:normalize_to_virtual_path
  - sources/infra/deepagent/middlewares/context_window.py:compact_tool_messages
confidence: medium
status: active
---

# 对外与对内接口

结论先行：中间件**没有面向业务的对外接口**——它只对 `build_worker` 暴露"给定上下文、产出中间件列表"这一件事。其余函数都是供中间件内部调用的纯函数，可独立测试。

## 对外接口（仅装配方使用）

| 接口 | 签名要点 | 返回 |
|---|---|---|
| 中间件装配入口（`registry`） | 入参 `MiddlewareBuildContext`（聚合 spec 开关、backend、观测钩子） | 有序中间件列表 |
| `MiddlewareBuildContext` | 构建期只读数据容器 | — |

约定：装配入口对同一上下文**幂等**，重复装配得到等价链；不应在装配过程中修改上下文。

## 对内接口（纯函数 / 钩子）

| 接口 | 作用 | 输入输出 |
|---|---|---|
| `normalize_to_virtual_path(path, ...)` | 把物理路径/带盘符路径转成 agent 可读的虚拟路径，避免把宿主目录结构泄露到模型上下文 | `str -> str` |
| `compact_tool_messages(messages, ...)` | 压缩工具返回的长消息，保留关键字段与占位提示，控制窗口占用 | 消息列表 -> 消息列表 |
| 准入校验桥（`bridge`） | 在工具调用前调用守卫裁决，拒绝时返回结构化错误给模型 | 工具调用 -> 允许/拒绝 |
| 遥测钩子（`telemetry`） | 在 agent/工具开始与结束时上报状态与耗时 | 事件 -> 副作用 |

## 契约要点

1. **纯函数优先**：`normalize_to_virtual_path` 与 `compact_tool_messages` 都不依赖全局状态，应可直接单测；新增逻辑请保持这一性质。
2. **不改变语义只改变表示**：路径归一与消息压缩都不得丢失可判读信息；压缩后的消息必须让模型仍知道"这里曾有内容"。
3. **拒绝要可读**：桥接层返回给模型的是原因文本（含建议路径），不是堆栈。
4. **钩子必须可缺省**：遥测钩子在未启用时链上不挂载该中间件，而不是挂一个空实现。

## 顺序契约（跨中间件）

链的顺序固定为：准入/守卫 → 工具参数洗白 → 上下文裁剪 → 遥测。原因：先拒绝再清洗可省无用计算；先裁剪再埋点统计才反映真实送入模型的规模。

详细装配顺序与状态影响见 [[repos/infra/submodules/横切中间件链/state-transition]]。
