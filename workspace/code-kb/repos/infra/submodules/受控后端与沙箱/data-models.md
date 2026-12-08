---
title: 受控后端与沙箱 数据模型
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/backends/permissions.py:PathAccessRule()
  - infra/backends/permissions.py:FileOperation()
  - infra/backends/factory.py:BackendProfile()
  - infra/backends/filesystem.py:GuardedFilesystemBackend()
  - infra/backends/sandbox.py:MAX_SHELL_OUTPUT_CHARS()
  - infra/backends/encoding_fallback.py:_BINARY_EXTS()
confidence: high
status: active
---

# 数据模型

本模块不持有业务实体，模型全部是**配置值对象**与**协议结果对象**两类。分层位置见 [[repos/infra/architecture]]，模块级定位见 [[repos/infra/overview]]。

## 1. 配置值对象（自有定义）

### `BackendProfile`
```python
BackendProfile = Literal["ephemeral", "wiki_restricted", "local_sandbox"]
```
后端画像枚举。新增取值需同步 `BackendFactory.create` 分支，见 [[repos/infra/submodules/受控后端与沙箱/feature-coupling]]。

### `FileOperation`
```python
FileOperation = Literal["read", "write", "edit", "list", "search"]
```
守卫校验的操作维度；`PathAccessRule.operations` 与 `resolve_and_validate(operation=...)` 共用该域。

### `PathAccessRule`（`@dataclass(frozen=True)`）
| 字段 | 类型 | 语义 |
|---|---|---|
| `pattern` | `str` | 相对白名单根的 fnmatch 模式，如 `gold/**` |
| `operations` | `Tuple[FileOperation, ...]` | 该规则生效的操作集合 |
| `mode` | `Literal["allow","deny"]` | allow 命中即放行并 `break`；deny 立即抛错 |
| `reason` | `str`（默认 `""`） | 拼进 `PermissionError` 的人读原因 |

不可变，可作为默认参数与模块级常量安全共享。

### 规则常量
- `WIKI_THREE_STAGE_RULES: Tuple[PathAccessRule, ...]` —— 4 条：`gold/*`、`gold/**`、`release/*`、`release/**`，均 deny `write`/`edit`。
- `DEFAULT_DENIED_PATTERNS: Tuple[str, ...]` —— 8 条敏感文件名/目录模式。

## 2. 数值常量

| 常量 | 值 | 落点 |
|---|---|---|
| `DEFAULT_SHELL_TIMEOUT_SEC` | `60.0` | 沙箱构造默认超时 |
| `MAX_SHELL_OUTPUT_CHARS` | `24000` | 输出截断阈值 |
| `fallback_grep_utf8.max_matches` | `500` | 降级检索条数上限 |
| `fallback_read_utf8.limit` | `2000` | 默认读取行数 |
| `_BINARY_EXTS` | `frozenset[str]`，约 30 项 | grep 降级时跳过二进制 |

## 3. 协议结果对象（来自 `deepagents.backends.protocol`）

本模块只**构造**、不**定义**这些类型（上游定义与消费方见 [[repos/infra/submodules/deepagent运行时/overview]]）：

- `ReadResult` —— 成功时由 `fallback_read_utf8` 以位置参数或 `content`/`output`/`text` 关键字构造；失败时 `ReadResult(error=...)`。
- `WriteResult` / `EditResult` —— 仅 `error` 分支被本模块构造。
- `FileInfo` —— `ls_info` / `glob_info` 的返回元素。
- `GrepMatch(path, line, text)` —— `path` 为 `/` 前缀虚拟路径，`line` 为 1-based 行号。
- `FileUploadResponse(path, error)` / `FileDownloadResponse(path, error)` —— 逐文件结果，`error` 取 `"permission_denied"`。
- `ExecuteResponse(output, exit_code, truncated)` —— 沙箱执行结果；`exit_code` 约定：`0` 成功、`1` 参数/策略/异常、`124` 超时。

## 4. 内部结构态

`GuardedFilesystemBackend` 实例态：`root_dir`/`cwd`（父类）、`virtual_mode`、`_guard`。
`GuardedLocalSandboxBackend` 追加：`_sandbox_id`、`_timeout_sec`、`_max_output_chars`、`_bash_bin`（构造期一次性探测）。
`WorkspacePathGuard` 实例态：`_roots: Tuple[Path, ...]`（首个即 `primary_root`）、`_rules`、`_denied_patterns`。

约束与失败语义见同目录 `constrains.md`。
