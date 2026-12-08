---
title: 受控后端与沙箱（infra/backends）
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/backends/__init__.py:__all__()
  - infra/backends/factory.py:BackendFactory.create()
  - infra/backends/filesystem.py:GuardedFilesystemBackend()
  - infra/backends/sandbox.py:GuardedLocalSandboxBackend()
confidence: high
status: active
depends-on:
  - repos/infra/overview
  - repos/infra/architecture
---

# 受控后端与沙箱（infra/backends）

## 定位

`infra/backends` 是 DeepAgents 在宿主侧的**存储与执行后端适配层**。它不实现 Agent 逻辑，只做三件事：把 `BackendProtocol` 契约落到本地磁盘、在全部文件操作前挂载一层路径安全守卫、并用容错层抹平 Windows 平台差异。整体架构见 [[repos/infra/architecture]]，上层运行时见 [[repos/infra/submodules/deepagent运行时/overview]]。

## 三种后端画像（Profile）

| Profile | 返回实现 | 宿主机副作用 | 典型场景 |
|---|---|---|---|
| `ephemeral` | `StateBackend`（纯内存） | 零 | 草稿推演、单测 |
| `wiki_restricted` | `GuardedFilesystemBackend` + `WIKI_THREE_STAGE_RULES` | 仅 debug 区可写 | 知识库三阶段治理 |
| `local_sandbox` | `GuardedLocalSandboxBackend`（`enable_shell=True`）或降级为 `GuardedFilesystemBackend` | 可执行 Shell | 需要 `execute` 的工程任务 |

画像选择唯一的入口是 `BackendFactory.create()`（详见 [[repos/infra/overview]] 的装配章节）。

## 文件职责矩阵

- `factory.py` — 画像到实例的构造函数，负责 root 白名单解析与规则拼装。
- `permissions.py` — `WorkspacePathGuard` 与声明式 `PathAccessRule`，安全边界的唯一真相源。
- `filesystem.py` — `GuardedFilesystemBackend`：同步/异步双份 API、Win 前缀剥离、异常降级。
- `sandbox.py` — `GuardedLocalSandboxBackend`：`execute`/`aexecute`、bash 探测、超时与截断。
- `encoding_fallback.py` — GBK/非 UTF-8 文件的读与检索纯 Python 兜底。
- `__init__.py` — 公开符号汇总，并在导入期强制 UTF-8 环境变量与 stdio 重配置。

## 设计取向

1. **拒绝 vs 降级分离**：权限类失败以 `PermissionError` 或结构化 `error=` 返回，不让异常炸穿状态图；列表类操作静默返回空集合。
2. **能力叠加而非重写**：持久化、rg 检索、虚拟路径映射全部复用 `deepagents` 原生实现，仅在其前/后置钩子上加守卫与容错。
3. **平台差异内聚**：`chcp 65001`、`PYTHONIOENCODING`、`\\?\` 前缀、`bash.exe` 定位等 Windows 细节全部收敛在本目录，不外溢到业务代码。

## 阅读顺序

`permissions.py` → `filesystem.py` → `sandbox.py` → `factory.py` → `encoding_fallback.py`。接口清单见同目录 `api-both.md`，硬性约束见 `constrains.md`。
