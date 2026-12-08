---
title: 受控执行后端 - 约束
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py
  - sources/infra/backends/permissions.py
  - sources/infra/backends/filesystem.py
  - sources/infra/backends/sandbox.py
  - sources/infra/backends/encoding_fallback.py
confidence: high
status: active
---

# 约束清单

## 约束索引

| ID | 类型 | 约束 | 来源 |
|---|---|---|---|
| C1 | 安全 | 目标路径必须落在 `allowed_roots` 白名单内，否则 `PermissionError` | `permissions.py` |
| C2 | 安全 | 命中 `DEFAULT_DENIED_PATTERNS`（`.env`/`*.pem`/`*.key`/`*.p12`/`*.pfx`/`.git/*`/`.git/**` 等 8 条）即拒 | `permissions.py` |
| C3 | 业务 | `wiki_restricted` 下 `gold/**`、`release/**` 的 `write`/`edit` 一律 deny | `permissions.py` |
| C4 | 安全 | 虚拟模式下路径不得含 `..`，且解析后必须仍在根内 | `filesystem.py` |
| C5 | 容量 | Shell 输出上限 `MAX_SHELL_OUTPUT_CHARS=24_000`，超出截断并置 `truncated` | `sandbox.py` |
| C6 | 时间 | 默认超时 `DEFAULT_SHELL_TIMEOUT_SEC=60.0`，超时强制终止并返回 `exit_code=124` | `sandbox.py` |
| C7 | 可用性 | 子进程必须 `stdin=DEVNULL`，防止交互式命令挂起 | `sandbox.py` |
| C8 | 编码 | 文本模式子进程必须 `encoding="utf-8"`、`errors="replace"` | `sandbox.py`/`filesystem.py` |
| C9 | 平台 | win32 必须以 `chcp 65001 >nul & ...` 前置 + `shell=True`；POSIX 走 `[bash, "-c", cmd]` | `sandbox.py` |
| C10 | 工具策略 | 长度 > 600 且形如 `python -c ... open(/write_text(`、`set-content`、`out-file` 的命令视为退化写文件，拒绝执行 | `sandbox.py` |
| C11 | 健壮性 | 文件操作异常必须转 `error` 结果对象，不得向状态图抛未知异常 | `filesystem.py` |
| C12 | 兼容性 | `\\\\?\\` 长路径前缀必须剥离 | `filesystem.py` |
| C13 | 装配 | 未知 `profile` 必须 `ValueError`；`extra_rules` 顺序追加于内置规则之后 | `factory.py` |

## 1. 路径与权限约束（C1~C4）

`resolve_and_validate` 三级校验不可短路：**白名单根** → **黑名单 `fnmatch`（同时匹配文件名与相对 posix 路径）** → **声明式规则（命中 `deny` 抛 `PermissionError`，命中 `allow` 即放行后续匹配）**。`operation` 不在 `rule.operations` 内的规则直接跳过，因此"只读保护"无法阻止 `list`/`search`。

## 2. 执行约束（C5~C10）

- 空命令直接返回错误，不进入进程创建；
- `cwd` 恒为 `guard.primary_root`，命令内 `cd`/绝对路径**不经护栏校验**，属已知残余风险（需靠规则与 Code Review 兜底）；
- 输出合成 `stdout` + `[STDERR]` 后再判截断；截断只作用于合并串；
- 环境变量仅额外注入 `PYTHONIOENCODING=utf-8`，其余继承父进程；
- `aexecute` 通过 `asyncio.to_thread` 复用同步实现，故超时为阻塞式计时，不中断已派生子进程组。

## 3. 编码与平台约束（C8~C9、C12）

任何依赖 `rg` 的检索都必须经过 UTF-8 兜底；`fallback_grep_utf8` 上限 `max_matches=500`，且跳过 `.git`/`__pycache__`/`node_modules`、二进制后缀与含 NUL 文件。包内 `__init__.py` 末尾以 `setdefault` 设置 `PYTHONUTF8`/`PYTHONIOENCODING`，而 `import` 顺序无法保证该设置早于 `deepagents` 初始化——**部署入口（如 `main.py` 首行）需自行重复设置**。

## 4. 反模式（禁止）

- ❌ 在 Shell 中拼接长脚本写文件（应使用 `write_file`/`edit_file`）；
- ❌ 用 `ls_info`/`glob_info` 的 `[]` 判断"目录为空"（可能是权限拒绝）；
- ❌ 为放开写入而篡改 `WIKI_THREE_STAGE_RULES` 或缩短 `allowed_roots` 之外的临时目录挂载；
- ❌ 绕过 `Guarded*Backend` 直接调用 `Path.read_text`/`subprocess.run`。

## 5. 待验证项

`deepagents` 版本的 `ReadResult`/`FileInfo` 字段口径（`fallback_read_utf8` 已做 `TypeError` 多形态兼容，说明跨版本存在不确定性）；仓库缺 `pyproject.toml`，依赖版本不可锁定。

相关：[[repos/infra/submodules/受控执行后端/overview]] · [[repos/infra/flows/沙箱命令执行与护栏/主干流程]]
