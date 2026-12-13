---
title: 受控文件与Shell命令执行
type: repo-usecase
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend
  - sources/infra/backends/encoding_fallback.py
confidence: high
status: active
entry-point:
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend
domain:
  - 受控执行
---

# 受控文件与Shell命令执行

**场景ID**: infra-UC-06
**模块**: `backends/`（`factory.py` / `permissions.py` / `filesystem.py` / `sandbox.py` / `encoding_fallback.py`）
**分类**: 写入/执行（越权防护）
**入口**: `BackendFactory.create()` → `GuardedFilesystemBackend` / `GuardedLocalSandboxBackend`

> 结论先行：所有文件与 Shell 操作都过**两道闸**——先由 `BackendFactory.create()` 按模式选出后端，再由 `WorkspacePathGuard` 做工作区边界三重校验。设计硬约束：**错误不抛穿**，一律转成可读错误文本回灌模型，让 agent 自我纠偏；同时编码多候选降级保证 Windows/Linux 一致。

## 业务流程概览

**流程列表**
1. `BackendFactory.create()` 依 spec 选择三模式之一：受控文件系统 / 受控本地沙箱 / 纯内存。
2. 文件类操作（`read`/`write`/`list`）：路径归一（`_strip_win_prefix` / `_resolve_path`）→ `WorkspacePathGuard` 校验 → 执行 → 编码降级回退。
3. Shell 类操作：`stdin=DEVNULL` → 超时熔断 → 输出截断 → `chcp 65001` 编码修正（Windows）→ bash 可执行定位。
4. 任一失败：结构化错误文本回灌模型，不抛穿。

**流程图**
```mermaid
graph TD
    A[工具调用请求] --> B[BackendFactory.create]
    B --> C{模式}
    C -->|文件系统| D[GuardedFilesystemBackend]
    C -->|沙箱| E[GuardedLocalSandboxBackend]
    C -->|内存| F[纯内存后端]
    D --> G[路径归一]
    E --> G
    G --> H{WorkspacePathGuard 校验}
    H -->|越界| I[结构化错误回灌]
    H -->|通过| J[执行]
    J --> K{成功?}
    K -->|否| I
    K -->|是| L[结果]
```

## 整体架构

```mermaid
sequenceDiagram
    participant T as 工具/中间件
    participant Fac as BackendFactory
    participant G as WorkspacePathGuard
    participant BE as 具体后端
    T->>Fac: create(spec)
    Fac-->>T: 后端实例
    T->>BE: read/write/list/execute
    BE->>G: 路径/命令边界校验
    G-->>BE: 放行或拒绝
    BE-->>T: 内容 / 截断输出 / 结构化错误
```

## 前置约束

**环境要求**
- 工作区根目录必须存在且可写；沙箱模式需可用的 shell（Windows `cmd` / POSIX `bash`）。
- 编码环境：包导入期注入 `PYTHONUTF8=1`；Windows 下 shell 需 `chcp 65001` 修正。

**输入校验**
- 路径必须经归一（去 Win 前缀、解析相对路径）后仍在工作区内。
- 命令不得逃逸工作区；超时与输出长度均有硬限。

## 详细业务流程

1. **后端模式选择** `[标签:需进一步拆解]`
   - 操作: `sources/infra/backends/factory.py:BackendFactory.create()`
   - 标签说明: 三模式**具体判据**为已知待核点（spec 字段名与优先级需固化）
2. **路径归一** `[标签:照搬或调用]`
   - 操作: `sources/infra/backends/filesystem.py:GuardedFilesystemBackend`（`_strip_win_prefix` / `_resolve_path`）
3. **边界三重校验** `[标签:照搬或调用]`
   - 操作: `sources/infra/backends/permissions.py:WorkspacePathGuard`
   - 分支: 越界 → 拒绝并回灌错误文本
4. **Shell 执行硬化** `[标签:需进一步拆解]`
   - 操作: `sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend`
   - 分支: `stdin=DEVNULL`、超时熔断、输出截断、`chcp 65001`、bash 定位
5. **编码多候选降级** `[标签:照搬或调用]`
   - 操作: `sources/infra/backends/encoding_fallback.py`
   - 分支: 非 UTF-8 内容按候选编码依次尝试

## 输入输出

| 类型 | 字段 | 数据结构 | 来源 | 必填 | 约束 |
|---|---|---|---|---|---|
| 输入 | 路径 | `str` | 工具参数 | 是 | 归一后须在工作区内 |
| 输入 | 命令 | `str` | 工具参数 | 是 | 受超时/输出限制 |
| 输出 | 文件内容/列表 | `str` / `list` | 后端 | — | 编码已降级 |
| 输出 | 命令输出 | `str`（截断） | 沙箱 | — | 超时则熔断 |
| 输出 | 失败文本 | 结构化错误 | 后端 | — | **回灌模型，不抛穿** |

## 异常与边界

| 情形 | 行为 |
|---|---|
| 路径越界 | `WorkspacePathGuard` 拦截，回灌错误文本 |
| 文件非 UTF-8 | 多候选编码降级 |
| 命令超时 | 熔断并返回部分输出/错误 |
| 输出过长 | 截断 |
| Windows 中文乱码 | `chcp 65001` 修正 |

## 相关页面

- 流程追踪表：[[repos/infra/candidate-flow]]（行 13、14、15）
- 上游 submodule：[[repos/infra/submodules/受控文件系统后端/overview]]、[[repos/infra/submodules/本地沙箱与权限守卫/overview]]
- 相关场景：[[repos/infra/usecases/装配并执行受控子智能体]]、[[repos/infra/usecases/Git操作与思考规划工具]]、[[repos/infra/usecases/工具技能与MCP能力供给]]
