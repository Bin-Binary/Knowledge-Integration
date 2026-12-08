---
title: 受控执行后端 - 数据模型
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendProfile
  - sources/infra/backends/permissions.py:PathAccessRule
  - sources/infra/backends/permissions.py:DEFAULT_DENIED_PATTERNS
  - sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend
  - sources/infra/backends/encoding_fallback.py:_BINARY_EXTS
confidence: high
status: active
---

# 数据模型

本子模块无状态机，仅有**声明式规则对象、枚举常量和响应对象**（响应对象来自 `deepagents.backends.protocol`）。

## 类型总览

```mermaid
classDiagram
    class BackendProfile {
        <<Literal>>
        ephemeral
        wiki_restricted
        local_sandbox
    }
    class FileOperation {
        <<Literal>>
        read
        write
        edit
        list
        search
    }
    class PathAccessRule {
        +str pattern
        +Tuple~FileOperation~ operations
        +str mode  # allow|deny
        +str reason
    }
    class WorkspacePathGuard {
        +Tuple~Path~ _roots
        +Tuple~PathAccessRule~ _rules
        +Tuple~str~ _denied_patterns
        +primary_root: Path
        +resolve_and_validate(raw_path, operation) Path
    }
    class GuardedLocalSandboxBackend {
        +str _sandbox_id
        +float _timeout_sec
        +int _max_output_chars
        +str _bash_bin
        +id: str
        +execute(command) ExecuteResponse
        +aexecute(command) ExecuteResponse
    }
    WorkspacePathGuard "1" o-- "*" PathAccessRule : rules
    GuardedLocalSandboxBackend --> WorkspacePathGuard : guard
```

## 枚举与常量

| 名称 | 取值 / 内容 | 用途 |
|---|---|---|
| `BackendProfile` | `ephemeral` \| `wiki_restricted` \| `local_sandbox` | 三档装配开关，越界即 `ValueError` |
| `FileOperation` | `read` \| `write` \| `edit` \| `list` \| `search` | `PathAccessRule.operations` 与 `resolve_and_validate` 的 `operation` 参数对齐 |
| `PathAccessRule.mode` | `allow` \| `deny` | `deny` 直接抛 `PermissionError`；`allow` 停止规则遍历放行 |
| `DEFAULT_DENIED_PATTERNS` | `.env`、`.env.*`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`.git/*`、`.git/**`（8 条 `Tuple[str, ...]`） | 全局敏感文件黑名单，对所有 profile 生效 |
| `WIKI_THREE_STAGE_RULES` | 4 条 `PathAccessRule`：`gold/*`、`gold/**`、`release/*`、`release/**` → `("write","edit")` + `deny` + 固定 `reason` | 仅 `wiki_restricted` 注入；`debug/**` 未显式写规则，即默认放行（实现为"不设 deny"） |
| `MAX_SHELL_OUTPUT_CHARS` | `24_000` | 输出字符上限 |
| `DEFAULT_SHELL_TIMEOUT_SEC` | `60.0`（float） | 默认命令超时 |
| `_BINARY_EXTS` | 约 30 个后缀（图片/压缩/二进制/字体/音视频/`sqlite` 等，`frozenset[str]`） | grep 降级时跳过二进制文件 |

## 结构说明

- **`PathAccessRule`**：`@dataclass(frozen=True)`，四字段 `pattern`（`fnmatch` glob）、`operations`（元组）、`mode`、`reason`（进 `PermissionError` 文案）。不可变，可安全作为 `WIKI_THREE_STAGE_RULES + extra_rules` 元组展开元素。
- **`WorkspacePathGuard`**：内部全部转为元组私有字段，构造期统一 `resolve()`；`primary_root` 为只读属性且是唯一默认根，同时被 sandbox 用作子进程 `cwd`。Guard 本身**无状态变更**，可多线程共用。
- **`GuardedLocalSandboxBackend`**：默认 `sandbox_id="local_guarded_sandbox"`、`timeout_sec=60.0`、`max_output_chars=24_000`，`_bash_bin` 在构造时一次性解析（运行期不重解析，故 PATH 变化不生效）。
- **响应对象**（来自 `deepagents.backends.protocol`）：`ReadResult`/`WriteResult`/`EditResult`（成功带内容、失败带 `error` 字符串）、`FileInfo`、`GrepMatch(path, line, text)`（`path` 为 `/` 前缀虚拟路径）、`FileUploadResponse`/`FileDownloadResponse`（`error="permission_denied"`）、`ExecuteResponse(output, exit_code, truncated)`。

## 关系

[[repos/infra/submodules/受控执行后端/overview]] · [[repos/infra/submodules/受控执行后端/api-both]] · [[repos/infra/submodules/受控执行后端/constrains]] · [[repos/infra/flows/受控文件读写与路径校验/主干流程]]
