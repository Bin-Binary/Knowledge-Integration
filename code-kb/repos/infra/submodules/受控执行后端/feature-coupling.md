---
title: 受控执行后端 - 功能耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/filesystem.py:_utf8_safe_subprocess_run
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/__init__.py
confidence: high
status: active
---

# 功能耦合

## 依赖方向

```mermaid
graph TD
    F["factory.BackendFactory"] --> P["permissions.WorkspacePathGuard"]
    F --> FS["filesystem.GuardedFilesystemBackend"]
    F --> SB["sandbox.GuardedLocalSandboxBackend"]
    SB -->|继承| FS
    SB --> P
    FS --> P
    FS --> EF["encoding_fallback"]
    FS -->|monkey-patch subprocess.run| DA["deepagents.backends.filesystem"]
    F -->|ephemeral| ST["deepagents StateBackend"]
    INIT["__init__.py 顶层 UTF-8 环境设置"] -.-> FS
```

- **强耦合（共享同一个 Guard 实例）**：`filesystem` 与 `sandbox` 均持有 `workspace_root` 对应的同一个 `WorkspacePathGuard`；`sandbox` 额外把 `guard.primary_root` 复用为子进程 `cwd`，因此"文件根"与"命令根"天然一致，改动 `allowed_roots` 顺序会同时改变两者。
- **继承耦合**：`GuardedLocalSandboxBackend` 继承 `GuardedFilesystemBackend`，Shell 能力是在文件能力之上叠加的；文件侧任何签名变更都会穿透到 sandbox。
- **隐式耦合（最脆弱点）**：`filesystem.py` 在导入期替换 `deepagents.backends.filesystem.subprocess.run`，依赖对方存在 `subprocess.run(...)` 调用与 `text`/`universal_newlines` 关键字；以函数 `__name__` 做幂等判断，属对第三方内部实现的猴子补丁，升级 `deepagents` 后需回归。
- **re-export 耦合**：`__init__.py` 先导入五个模块，再在包末尾 `setdefault("PYTHONUTF8","1")`/`PYTHONIOENCODING` 并对 win32 的 `stdout`/`stderr` 执行 `reconfigure(encoding="utf-8", errors="replace")`；导出清单 `__all__` 是上层唯一稳定契约。

## 功能耦合点

| 功能 | 耦合组件 | 说明 |
|---|---|---|
| profile 装配 | `Literal` 元组 + 运行时 `if/elif` | 新增 profile 必须同步 `BackendProfile`、`create()` 分支与文档，否则直接落到 `ValueError` |
| 三阶段只读保护 | `WIKI_THREE_STAGE_RULES`（`gold/*`、`gold/**`、`release/*`、`release/**` 对 `write`/`edit` deny） | 仅 `wiki_restricted` 自动注入；`local_sandbox` 不注入，仅用 `extra_rules` |
| 敏感文件隔离 | `DEFAULT_DENIED_PATTERNS` 8 条（`.env`、`.env.*`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`.git/*`、`.git/**`） | 对所有 profile 生效，可整体替换但不可"只增不减" |
| 虚拟路径风格 | `virtual_mode=True` + Guard 的 `lstrip("/")` 映射 | Agent 传 `/debug/a.md` 时，先判物理存在性，不存在则视作工作区相对路径 |
| Windows 兼容 | `_strip_win_prefix()`、`chcp 65001` 前置、`find_bash_executable()` | 三处独立实现，分别服务路径、Shell、进程启动 |
| 静默降级 | `ls_info`/`glob_info` 返回 `[]` | 与 `read/write` 的 `error` 字段语义不同，上层无法区分"空目录"与"被拒" |

## 跨模块耦合

- **运行时装配**：`deepagent` 侧按 Worker 规格传 `profile`/`workspace_root`/`enable_shell`，是唯一出口；`local_sandbox + enable_shell=False` 的降级行为会静默移除 `execute` 工具可用性。
- **异常体系**：本模块主动抛出的 `PermissionError`/`ValueError` 需由 [[repos/infra/submodules/异常体系与映射/overview]] 翻译；若上层未映射，将退化为普通工具错误。
- **配置漂移风险**：父页 [[repos/infra/overview]] 已声明"以代码为准"，README 中的后端描述与当前实现存在漂移。

流程入口：[[repos/infra/flows/受控文件读写与路径校验/主干流程]]、[[repos/infra/flows/沙箱命令执行与护栏/主干流程]]
