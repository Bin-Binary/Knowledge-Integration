---
title: 受控后端与沙箱 硬性约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/backends/permissions.py:resolve_and_validate()
  - infra/backends/permissions.py:DEFAULT_DENIED_PATTERNS()
  - infra/backends/filesystem.py:upload_files()
  - infra/backends/sandbox.py:execute()
  - infra/backends/sandbox.py:is_degenerate_file_write_command()
  - infra/backends/encoding_fallback.py:_BINARY_EXTS()
confidence: high
status: active
---

# 硬性约束

以下为不可协商的实现约束，回归时逐条核对。上下文见 [[repos/infra/submodules/受控后端与沙箱/overview]]、[[repos/infra/overview]] 与 [[repos/infra/architecture]]。

## 安全约束

1. **白名单唯一入口**：任何文件操作的路径必须先经 `WorkspacePathGuard.resolve_and_validate`。绕过守卫直接调用父类方法即视为安全缺陷。
2. **强制黑名单不管控根**：`DEFAULT_DENIED_PATTERNS`（`.env`、`.env.*`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`.git/*`、`.git/**`）对主名与相对 posix 路径双匹配，且不接受 profile 关闭。
3. **gold/release 只读**：命中 `WIKI_THREE_STAGE_RULES` 的 `write`/`edit` 必须抛 `PermissionError`，只允许 `read`/`list`/`search`。禁止 Agent 绕过组织流水线直改。
4. **越界即拒**：`..` 段、符号链接逃逸、`relative_to` 失败三种情形分别由守卫与 `_resolve_path` 拦截，二者不得只保留一层。

## 失败语义约束

| 场景 | 允许行为 | 禁止行为 |
|---|---|---|
| `ls_info` / `glob_info` 越权或异常 | 返回 `[]` | 抛异常 |
| `read` / `write` / `edit` 失败 | 返回带 `error=` 的结果对象 | 抛异常穿透状态图 |
| `grep_raw` 失败 | 返回 `str` 错误文本 | 抛异常 |
| `upload` / `download` 单文件失败 | 该条 `error="permission_denied"`，其余继续 | 整批中断 |

## 执行约束

1. 空/空白 `command` 直接返回 `exit_code=1`，"参数错误: command 不能为空"。
2. 反退化护栏：长度 > 600 字符且命中 `python -c`+`open(`/`write_text(`、`set-content`、`out-file` 特征时，拒绝执行并提示改用 `write_file`/`edit_file`。
3. 超时默认 60s，超时返回 `exit_code=124`；输出默认上限 24000 字符，超出追加 `... [输出已截断]` 并置 `truncated=True`。
4. 子进程必须 `stdin=DEVNULL`（防交互挂起）、`text=True` + `encoding="utf-8"` + `errors="replace"`；Windows 侧前置 `chcp 65001 >nul`。
5. 沙箱 `cwd` 固定为 `guard.primary_root`，不得改为进程 cwd 或任意子目录。

## 平台约束

1. `__init__.py` 必须在导入期 `setdefault` `PYTHONUTF8=1` 与 `PYTHONIOENCODING=utf-8`，Windows 下对 stdout/stderr `reconfigure(encoding="utf-8", errors="replace")`。移除该段会导致中文输出乱码/崩溃。
2. Windows Win32 扩展前缀 `\\?\` 在构造与 `_resolve_path` 两处必须剥离，否则路径比较与相对化失效。
3. `fallback_grep_utf8` 必须跳过 `.git`/`__pycache__`/`node_modules`、`_BINARY_EXTS` 内扩展名、以及前 4096 字节含 `\x00` 的文件，且默认 `max_matches=500` 封顶。

## 兼容性约束

1. `deepagents.backends.filesystem.subprocess.run` 的 monkeypatch 必须**幂等**（以 `__name__` 判定）并保留 `_orig_da_subprocess_run` 备份。
2. `fallback_read_utf8` 须兼容 `ReadResult` 的 dataclass / pydantic 两种构造形态（探测 `content`/`output`/`text` 字段）。
3. `max_matches`、`limit`、`timeout_sec`、`max_output_chars` 通过参数与常量暴露，不得在业务层硬编码覆盖。
4. `ephemeral` 画像必须保持零宿主机副作用——不得在此分支创建目录、写文件或启动子进程。

耦合影响见同目录 `feature-coupling.md`；这些约束由 [[repos/infra/submodules/deepagent运行时/overview]] 的工具调用面直接承受。
