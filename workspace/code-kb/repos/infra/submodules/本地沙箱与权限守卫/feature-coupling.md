---
title: 本地沙箱与权限守卫 · 特性耦合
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

# 特性耦合：本地沙箱与权限守卫
> 安全边界是横切关注点：守卫策略、沙箱执行、后端选择三者共享同一套"合法工作区"约定。

## 耦合关系图

```mermaid
flowchart LR
    B([本地沙箱与权限守卫]) -- 共享状态(工作区根) --> F1[受控文件系统后端]
    B -- 直接调用 --> F2[工具层受控 Git / shell 工具]
    B -- 配置(三模式) --> F3[BackendFactory 装配]
    B -- 协议级耦合(错误文案) --> F4[执行器回灌模型]
    B -- 客户端隔离(子进程) --> F5[宿主 shell / OS]
```

## 耦合的特性

- **受控文件系统后端**：耦合点 = 工作区根与守卫实例；两侧必须对边界定义一致。见 [[repos/infra/submodules/受控文件系统后端/overview]]。
- **工具层受控工具**：耦合点 = 工具传入的工作目录/路径假设，越界会直接被守卫拒绝。
- **BackendFactory 装配**：耦合点 = 三模式判据与默认值；模式变化等价于安全面变化。见 [[repos/infra/submodules/运行时工厂与执行器/overview]]。
- **执行器错误回灌**：协议级耦合——错误文本格式是模型自纠依据。
- **宿主 shell**：进程级耦合——子进程环境变量、代码页、PATH 影响执行结果（低置信度：环境继承细节未逐行核对）。

## 耦合方式

| 机制 | 说明 | 方向 |
|---|---|---|
| 共享状态 | 工作区根、守卫实例 | 双向 |
| 直接调用 | 工具 → 沙箱执行 / 守卫校验 | 单向 |
| 配置 | 三模式决定后端形态 | 装配 → 运行 |
| 协议级耦合 | 错误文本与输出裁剪约定 | 双向 |

## 解耦边界与注意

- **牵连点**：改工作区根 → 文件后端、沙箱、守卫、单测四处；改超时/截断阈值 → 影响长任务成功率和上下文预算。
- **同步检查**：新增受控命令能力必须同时校验 stdin/超时/截断三项；新增后端模式必须同步守卫接入。
- **外部知识缺失**：三模式具体判据与默认模式的选择逻辑未在源码确证（低置信度），归 supplements 阶段补。
