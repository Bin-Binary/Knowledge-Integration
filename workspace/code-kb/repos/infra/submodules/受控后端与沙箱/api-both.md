---
title: 受控后端与沙箱 API（同步/异步双契约）
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/backends/factory.py:BackendFactory.create()
  - infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate()
  - infra/backends/filesystem.py:read()
  - infra/backends/filesystem.py:aread()
  - infra/backends/sandbox.py:execute()
  - infra/backends/sandbox.py:find_bash_executable()
  - infra/backends/encoding_fallback.py:fallback_grep_utf8()
confidence: high
status: active
---

# 受控后端与沙箱 API

本模块对外暴露的全部符号均经 `infra/backends/__init__.py` 的 `__all__` 收敛。上下文见 [[repos/infra/submodules/受控后端与沙箱/overview]]，装配位置见 [[repos/infra/architecture]]，主要调用方为 [[repos/infra/submodules/deepagent运行时/overview]]。

## 1. 工厂入口

```python
BackendFactory.create(
    profile: BackendProfile = "ephemeral",
    *,
    workspace_root: str | Path | None = None,
    allowed_roots: Sequence[str | Path] | None = None,
    extra_rules: Sequence[PathAccessRule] = (),
    enable_shell: bool = False,
    shell_timeout_sec: float = 60.0,
) -> BackendProtocol
```

- 未传 `workspace_root` 时回退 `Path.cwd()`；所有 root 一律 `.resolve()` 后去重。
- `wiki_restricted` 规则集 = `WIKI_THREE_STAGE_RULES + extra_rules`；`local_sandbox` **只**用 `extra_rules`（不叠加金库只读规则）。
- 未知 profile 抛 `ValueError`。

## 2. 安全守卫

- `WorkspacePathGuard(allowed_roots, *, rules=(), denied_patterns=DEFAULT_DENIED_PATTERNS)`
- `guard.resolve_and_validate(raw_path, operation="read"|"write"|"edit"|"list"|"search") -> Path`
  - 通过 → 绝对 `Path`；越权/命中黑名单/命中 deny 规则 → `PermissionError`。
  - 以 `/` 开头且非真实存在路径时按**虚拟根**处理，剥离前导斜杠。
- `guard.primary_root` 属性：沙箱 Shell 的 `cwd` 取值来源。

守卫规则的整体语义在 [[repos/infra/overview]] 中由知识闭环章节统一定义，本目录只负责落实现。

## 3. 文件系统后端（双份 API）

`GuardedFilesystemBackend(root_dir, guard, *, virtual_mode=True)` 对每个操作先 `resolve_and_validate` 再委托父类：

| 同步 | 异步 | 失败行为 |
|---|---|---|
| `ls_info` / `glob_info` | `als_info` / `aglob_info` | 返回 `[]` |
| `read` | `aread` | `ReadResult(error=...)`，`UnicodeError` 转 fallback |
| `write` | `awrite` | `WriteResult(error=...)` |
| `edit` | `aedit` | `EditResult(error=...)`，编码错先重写为 UTF-8 再重试 |
| `grep_raw` | `agrep_raw` | 返回 `str` 错误文本，`UnicodeError` 转 fallback |
| `upload_files` / `download_files` | `aupload_files` / `adownload_files` | 逐条 `error="permission_denied"` |

所有 `a*` 方法当前为 `to_thread`/同步直调实现，语义与同步版完全一致。

## 4. 沙箱后端

- `GuardedLocalSandboxBackend(root_dir, guard, *, sandbox_id="local_guarded_sandbox", timeout_sec=60.0, max_output_chars=24000)`
- `id` → `sandbox_id`；`execute(command) -> ExecuteResponse(output, exit_code, truncated)`；`aexecute` 走 `asyncio.to_thread`。
- 辅助：`find_bash_executable()`（`which bash` → Git for Windows `bin/usr/bin/bash.exe` → 环境变量目录 → 裸 `"bash"`）；`is_degenerate_file_write_command(command)`（>600 字符且命中内联写文件特征即判退化）。

## 5. 编码容错

- `fallback_read_utf8(target, file_path, offset=0, limit=2000) -> ReadResult`：`errors="replace"` 逐行编号并加 `@@ lines a-b of N @@` 头，兼容 `ReadResult` 构造签名差异。
- `fallback_grep_utf8(base, clean_cwd, pattern, glob=None, max_matches=500) -> list[GrepMatch] | str`：跳过 `.git`/`__pycache__`/`node_modules`、二进制扩展名与含 NUL 文件，返回 `/` 前缀虚拟路径。

## 6. 常量

`DEFAULT_DENIED_PATTERNS`、`WIKI_THREE_STAGE_RULES`、`MAX_SHELL_OUTPUT_CHARS=24000`、`DEFAULT_SHELL_TIMEOUT_SEC=60.0`。
