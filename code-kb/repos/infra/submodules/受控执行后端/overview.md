---
title: 受控执行后端
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend.execute()
  - sources/infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate()
  - sources/infra/backends/encoding_fallback.py:fallback_read_utf8()
  - sources/infra/backends/__init__.py
confidence: high
status: active
depends-on:
  - infra/异常体系与映射
  - infra/模型适配与容灾
---

# 受控执行后端

## 模块定义

`infra/backends/` 是文件系统与本地命令执行的**唯一收敛入口**：把"路径越界、敏感文件、只读区、危险命令、超时、超大输出、Windows 编码崩溃"全部转成**显式失败或结构化降级**，而不是静默放行或炸穿状态图。

- 输入：一个 `BackendProfile` + 工作区根目录 + 可选声明式路径规则。
- 输出：满足 `BackendProtocol`（文件读写/grep/glob/上传下载）或 `SandboxBackendProtocol`（`execute`/`aexecute`）的后端实例。
- 不负责：业务工具语义、Prompt、Agent 装配（见 [[repos/infra/submodules/模型适配与容灾/overview]] 之外的运行时页）。

## 子模块组成

| 文件 | 职责 | 关键符号 |
|---|---|---|
| `factory.py` | profile → 后端实例的装配开关 | `BackendProfile`、`BackendFactory.create()` |
| `permissions.py` | 三级路径校验与声明式规则 | `WorkspacePathGuard`、`PathAccessRule`、`WIKI_THREE_STAGE_RULES`、`DEFAULT_DENIED_PATTERNS` |
| `filesystem.py` | 受控文件操作 + UTF-8/编码容错 + Win32 前缀清理 | `GuardedFilesystemBackend` |
| `sandbox.py` | Shell 解锁、超时熔断、输出截断、退化写文件拦截 | `GuardedLocalSandboxBackend` |
| `encoding_fallback.py` | 原生 rg/read 崩溃后的纯 Python 降级 | `fallback_read_utf8()`、`fallback_grep_utf8()` |

## 三种 profile 的装配语义

`BackendProfile = Literal["ephemeral", "wiki_restricted", "local_sandbox"]`：

- `ephemeral` → 纯内存 `StateBackend`，零宿主机副作用；
- `wiki_restricted` → `GuardedFilesystemBackend(virtual_mode=True)`，规则 = `WIKI_THREE_STAGE_RULES + extra_rules`，使 `gold/**`、`release/**` 对 `write`/`edit` 强制拒绝；
- `local_sandbox` → 承载 `extra_rules` 的 Guard；`enable_shell=True` 时升级为 `GuardedLocalSandboxBackend`，`enable_shell=False` 时**降级**为 `GuardedFilesystemBackend`（仅文件工具，无 shell）；
- 未知 profile → `ValueError("Unsupported backend profile: ...")`。

工作区根：`workspace_root` 缺省取 `Path.cwd()`，`allowed_roots` 逐个 `resolve()` 后去重追加；`primary_root` 恒为第一个根，同时是 sandbox 的 `cwd`。

## 关键能力与边界

- **路径护栏**：所有文件类操作先 `resolve_and_validate()`；`ls_info`/`glob_info` 越权时**静默返回 `[]`**，`read`/`write`/`edit`/`grep_raw` 返回带 `error` 的结果对象，上传/下载返回 `permission_denied`。
- **执行护栏**：`execute` 只做空命令检查、退化写文件命令拦截、超时（`exit_code=124`）与 24 000 字符截断；**命令字符串本身不解析路径**，仅以 `primary_root` 为 `cwd`，故 Shell 内的文件越界属残余风险。
- **编码护栏**：`read`/`edit`/`grep_raw` 捕获 `UnicodeError` 后转 Python 降级实现；`filesystem.py` 导入期幂等 monkey-patch `deepagents.backends.filesystem.subprocess.run`，为文本模式补 `encoding="utf-8"`/`errors="replace"`。

## 相关页面

[[repos/infra/submodules/受控执行后端/api-both]] · [[repos/infra/submodules/受控执行后端/constrains]] · [[repos/infra/submodules/受控执行后端/data-models]] · [[repos/infra/submodules/受控执行后端/feature-coupling]]

流程：[[repos/infra/flows/受控文件读写与路径校验/主干流程]]、[[repos/infra/flows/沙箱命令执行与护栏/主干流程]]
