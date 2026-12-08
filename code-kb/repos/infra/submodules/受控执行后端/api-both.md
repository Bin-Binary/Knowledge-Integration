---
title: 受控执行后端 - 双端 API
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create()
  - sources/infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate()
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend.read()
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend.execute()
  - sources/infra/backends/encoding_fallback.py:fallback_grep_utf8()
confidence: high
status: active
---

# 双端 API（供 Agent 工具消费 / 供上层装配）

## 一、装配端 API（上层 → 后端）

| API | 签名要点 | 返回/副作用 |
|---|---|---|
| `BackendFactory.create()` | `(profile="ephemeral", *, workspace_root=None, allowed_roots=None, extra_rules=(), enable_shell=False, shell_timeout_sec=60.0)` | `BackendProtocol`；未知 profile 抛 `ValueError` |
| `WorkspacePathGuard(...)` | `(allowed_roots, *, rules=(), denied_patterns=DEFAULT_DENIED_PATTERNS)` | 空 roots 回落到 `cwd`；`primary_root` 属性 = 首个根 |
| `GuardedFilesystemBackend(...)` | `(root_dir, guard, *, virtual_mode=True)` | 剥离 `\\?\` 长路径前缀后调父类 |
| `GuardedLocalSandboxBackend(...)` | `(root_dir, guard, *, sandbox_id="local_guarded_sandbox", timeout_sec=60.0, max_output_chars=24000)` | `id` 属性返回 `sandbox_id`；构造时解析 bash 路径 |

## 二、工具端 API（Agent 工具 → 后端）

同步/异步成对，异步均为 `async def` 直接回调同步实现（`aread`≈`read`、`aexecute` 用 `asyncio.to_thread`）：

| 方法 | 校验 operation | 越权/异常时的返回 |
|---|---|---|
| `ls_info(path)` / `als_info` | `"list"` | `[]`（静默） |
| `glob_info(pattern, path="/")` / `aglob_info` | `"search"` | `[]`（静默） |
| `read(file_path, offset=0, limit=2000)` / `aread` | `"read"` | `ReadResult(error=...)`；`UnicodeError` → `fallback_read_utf8` |
| `write(file_path, content)` / `awrite` | `"write"` | `WriteResult(error=...)` |
| `edit(file_path, old_string, new_string, replace_all=False)` / `aedit` | `"edit"` | `EditResult(error=...)`；`UnicodeError` → 先以 `errors="replace"` 重写为 UTF-8 再重试 |
| `grep_raw(pattern, path=None, glob=None)` / `agrep_raw` | `"search"` | `str(错误信息)`；`UnicodeError` → `fallback_grep_utf8` |
| `upload_files([(path, bytes)])` / `aupload_files` | `"write"`（逐条） | `FileUploadResponse(error="permission_denied")` |
| `download_files([path])` / `adownload_files` | `"read"`（逐条） | `FileDownloadResponse(error="permission_denied")` |
| `execute(command)` / `aexecute` | 无路径校验 | `ExecuteResponse(output, exit_code, truncated)` |

## 三、校验与执行契约

- `WorkspacePathGuard.resolve_and_validate(raw_path, operation="read") -> Path`：返回解析后的绝对路径；失败抛 `PermissionError`（白名单外 / 命中黑名单 / 命中 `deny` 规则）。
- `execute()` 失败码约定：空命令 → `exit_code=1`；退化写文件命令 → `exit_code=1` + `[TOOL_POLICY]` 提示；超时 → `exit_code=124`；其他异常 → `exit_code=1`；正常则透传 `returncode`。
- 输出合成：`stdout` + `[STDERR]\n...`，超过 `max_output_chars`（默认 `MAX_SHELL_OUTPUT_CHARS=24_000`）截断并置 `truncated=True`；全空输出返回 `(命令执行完成，无标准输出)`。
- 编码降级：`fallback_read_utf8(target, file_path, offset=0, limit=2000)`（`errors="replace"` + `@@ lines a-b of n @@` 头）；`fallback_grep_utf8(base, clean_cwd, pattern, glob=None, max_matches=500)`（跳过 `.git`/`__pycache__`/`node_modules`、二进制后缀、含 NUL 字节文件）。
- `find_bash_executable()`：`shutil.which("bash")` → Git for Windows 安装目录（由 `git` 路径与 `ProgramFiles`/`LocalAppData` 推导）→ 兜底字符串 `"bash"`。
- `is_degenerate_file_write_command(command)`：仅当长度 > 600 且命中 `python -c`/`open(`/`write_text(`/`set-content`/`out-file` 特征时为真。

相关：[[repos/infra/submodules/受控执行后端/overview]] · [[repos/infra/flows/沙箱命令执行与护栏/主干流程]]
