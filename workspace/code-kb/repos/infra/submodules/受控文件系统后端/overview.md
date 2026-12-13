---
title: 受控文件系统后端
type: overview
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/filesystem.py
  - sources/infra/backends/encoding_fallback.py
  - sources/infra/backends/permissions.py:WorkspacePathGuard
confidence: medium
status: active
depends-on:
  - infra/本地沙箱与权限守卫
  - infra/运行时工厂与执行器
---

# infra / 受控文件系统后端 子模块概览
> 面向 agent 的受控文件读写后端：把 LLM 给出的路径归一化为工作区内绝对路径、经权限守卫校验后执行 IO，并在非 UTF-8 内容上走编码降级；失败以结构化错误回灌模型而非抛穿。

## 模块定义

受控文件系统后端负责实现 `infra` 中「agent 与文件系统之间的唯一受控通道」：`GuardedFilesystemBackend` 提供读、写、列目录等受控操作，内部完成 Windows 前缀剥离与相对路径解析，并委派 `WorkspacePathGuard` 做边界校验；非 UTF-8 文件由 `encoding_fallback` 实现 GBK 等编码的降级读取。

## 子模块上下文

```mermaid
graph TD
    Repo["infra 仓"] --> Self["本子模块: 受控文件系统后端"]
    Guard["本地沙箱与权限守卫"] -->|路径校验| Self
    Self -->|后端实例| Fac["运行时工厂与执行器"]
    Enc["encoding_fallback"] -->|解码降级| Self
    Self -->|工具层调用| Tools["工具自发现注册"]
```

- 所属仓：[[repos/infra/overview]]（`backends/` 能力域）。
- 仓库级逻辑视图：[[repos/infra/architecture]]。
- 本子模块与 [[repos/infra/submodules/本地沙箱与权限守卫/overview]] 同属后端族：本者管**文件**，后者管**进程与边界**。

## 模块职责与组织

```mermaid
graph TD
    P["路径归一单元: _strip_win_prefix / _resolve_path"] --> G["边界校验单元: WorkspacePathGuard"]
    G --> IO["执行单元: 读/写/列目录"]
    IO --> D["编码降级单元: encoding_fallback(GBK 等)"]
    IO --> E["错误结构化单元: 失败转可读文本回灌 LLM"]
```

## 名词解释

- `GuardedFilesystemBackend`：受控文件系统后端实现，所有文件操作必须经其入口。
- `_strip_win_prefix`：剥离模型可能给出的 Windows 盘符/冗余前缀，使其成为工作区相对路径。
- `_resolve_path`：把归一后的相对路径解析为工作区内绝对路径，再交守卫校验。
- 编码降级：UTF-8 解码失败时按 GBK 等候选编码重试读取。

## 职责边界

**负责：**
- 路径归一化与工作区绝对路径解析。
- 受控读写、目录列举。
- 非 UTF-8 内容解码降级。
- 文件操作失败的结构化错误构造。

**不负责：**
- 权限策略判定与边界定义（归 [[repos/infra/submodules/本地沙箱与权限守卫/overview]]，置信度:高）。
- 命令执行与超时熔断（归 [[repos/infra/submodules/本地沙箱与权限守卫/overview]]，置信度:高）。
- 后端选择策略（归 [[repos/infra/submodules/运行时工厂与执行器/overview]] 中的 `BackendFactory.create()`，置信度:中）。

## 依赖边界

| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| 第三方 `deepagents` 后端基类/协议 | filesystem backend 接口契约 | [[repos/infra/api-depend]] |
| Python 标准库 `pathlib` / `codecs` | 路径与编码 | — |

## 相关流程

- 候选流程「受控文件读写与编码降级流」：见 [[repos/infra/candidate-flow]]。
