---
title: 本地沙箱与权限守卫
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/sandbox.py
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/factory.py:BackendFactory.create()
confidence: medium
status: active
depends-on:
  - infra/受控文件系统后端
  - infra/运行时工厂与执行器
---

# infra / 本地沙箱与权限守卫 子模块概览
> agent 执行能力的边界层：以 `WorkspacePathGuard` 对路径做三重校验，以 `GuardedLocalSandboxBackend` 在受控 shell 中执行命令（跨平台 bash 查找、UTF-8 代码页、stdin 关闭、超时熔断、输出截断），并由 `BackendFactory` 三模式选择后端。

## 模块定义

本地沙箱与权限守卫负责实现 `infra` 中「把模型的操作请求约束在工作区内并可安全回滚/中断」的职责：权限守卫定义并校验允许访问的路径边界；本地沙箱后端负责受控命令执行与输出治理；后端工厂按配置决定使用受控文件系统、受控本地沙箱或纯内存模式。

## 子模块上下文

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 本地沙箱与权限守卫"]
    Self -->|校验服务| Fs["受控文件系统后端"]
    Self -->|后端实现| Fac["运行时工厂与执行器"]
    Self -->|"三模式选择 BackendFactory"| Mode["后端选择策略"]
    Self -->|结构化错误| Runner["执行器回灌模型"]
```

- 所属仓：[[repos/infra/overview]]（`backends/` 能力域安全边界）。
- 仓库级逻辑视图：[[repos/infra/architecture]]。
- 本子模块是全仓**唯一允许触达进程执行**的位置，安全风险集中于此。

## 模块职责与组织

```mermaid
graph TD
    G["权限单元: WorkspacePathGuard 三重校验"] --> S["沙箱单元: GuardedLocalSandboxBackend"]
    S --> B["bash 定位单元: 跨平台查找"]
    S --> C["编码页单元: chcp 65001 (Windows)"]
    S --> I["IO 隔离单元: stdin=DEVNULL"]
    S --> T["熔断单元: 超时 + 输出截断"]
    S --> A["反退化护栏单元"]
    F["BackendFactory.create()"] --> Mode["模式裁决: filesystem / sandbox / memory"]
```

## 名词解释

- `WorkspacePathGuard`：路径守卫，实施三重校验（形态归一、边界归属、越界拒绝）。
- `GuardedLocalSandboxBackend`：受控本地 shell 后端，负责命令执行与输出治理。
- **反退化护栏**：防止执行结果退化为不可用状态（如编码乱码、空输出误判为成功）的保护逻辑（低置信度：具体判据未逐行核对）。
- **三模式**：后端工厂提供的 filesystem / sandbox / memory 三种运行形态（命名据 Step#1 扫描，具体判据待核）。

## 职责边界

**负责：**
- 路径边界定义与校验，向文件后端与工具层提供服务。
- 受控命令执行的进程治理（编码页、stdin、超时、截断）。
- 后端模式选择（经 `BackendFactory.create()`）。

**不负责：**
- 文件内容读写与编码降级（归 [[repos/infra/submodules/受控文件系统后端/overview]]，置信度:高）。
- 工具权限白名单（agent 级工具可见性，归 [[repos/infra/submodules/子智能体装配与中间件链/overview]]，置信度:中）。
- 操作系统级容器/虚拟机隔离（仓内未实现，由宿主环境提供，置信度:中）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| 第三方 `deepagents` sandbox/backend 协议 | 执行后端接口契约 | [[repos/infra/api-depend]] |
| 宿主操作系统 shell（bash / cmd） | 命令执行与代码页设置 | — |

## 相关流程

- 候选流程「受控 Shell 执行流」「受控文件读写与编码降级流」：见 [[repos/infra/candidate-flow]]。
