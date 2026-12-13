---
title: 本地沙箱与权限守卫 · 接口
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/sandbox.py
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/factory.py:BackendFactory.create()
confidence: medium
status: active
---

# 接口：本地沙箱与权限守卫
> 对外提供「后端实例创建、受控命令执行、路径边界校验」三类入口。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `BackendFactory.create()` | 工厂方法 | 按配置裁决并创建后端（filesystem / sandbox / memory） | spec 后端相关字段 | 后端实例 | [[repos/infra/api-surface]] |
| `GuardedLocalSandboxBackend` 执行 | 后端方法（继承 deepagents sandbox 协议） | 在受控 shell 中执行命令 | 命令串、工作目录、超时 | 输出文本 / 结构化错误 | [[repos/infra/api-depend]] |
| `WorkspacePathGuard` 校验 | 校验方法 | 三重校验路径合法性 | 路径（相对/绝对）、工作区根 | 通过 / 拒绝（含原因） | — |
| bash 定位 | 内部函数 | 跨平台查找可用 bash | 无/环境提示 | bash 可执行路径 | — |
| 输出截断 | 内部策略 | 超长输出裁剪 | 原始输出、阈值 | 截断输出 + 提示 | — |

## 错误语义（对外可观测）

| 场景 | 表现 |
|---|---|
| 路径越界 | 守卫拒绝 → 结构化错误文本回灌模型 |
| 命令超时 | 熔断并返回超时错误文本，进程终止 |
| 输出超长 | 截断并标注，避免撑爆上下文 |
| bash 不存在 | 定位失败 → 明确错误文本 |

## 调用方

- 装配侧：[[repos/infra/submodules/运行时工厂与执行器/overview]]（`BackendFactory.create()`）。
- 校验服务消费方：[[repos/infra/submodules/受控文件系统后端/overview]]。
- 工具层：第 3 组「工具自发现注册」中的受控 Git / shell 类工具。
