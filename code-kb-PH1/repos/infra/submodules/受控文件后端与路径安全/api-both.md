---
title: 受控文件后端与路径安全 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend
  - sources/infra/backends/permissions.py:WorkspacePathGuard
confidence: high
status: active
---

# 对外与对内接口

结论先行：对外只有两个面——**工厂入口 `BackendFactory.create`** 与**后端对象本身**（实现 `deepagents` 的 `BackendProtocol`）。守卫 `WorkspacePathGuard` 是内部实现细节，但因为安全语义关键，单独作为"对内接口"列出。

## 对外接口（跨模块可用）

| 接口 | 签名要点 | 返回 | 使用方 |
|---|---|---|---|
| `BackendFactory.create` | `profile: BackendProfile`, `workspace_root`, `allowed_roots`, `extra_rules`, `enable_shell`, `shell_timeout_sec` | backend 实例 | [[repos/infra/submodules/DeepAgent运行时装配/overview]] |
| `GuardedFilesystemBackend.read / aread` | `file_path` | 文件内容字符串 | 文件类工具 |
| `GuardedFilesystemBackend.write / awrite` | `file_path`, `content` | 写入结果描述 | 文件类工具 |
| `GuardedFilesystemBackend.edit / aedit` | 旧串→新串替换 | 替换结果 | 编辑类工具 |
| `GuardedFilesystemBackend.grep_raw / agrep_raw` | `pattern`, `glob` | 匹配行文本 | 检索类工具 |
| `GuardedFilesystemBackend.glob_info / ls_info` | 路径模式 | 条目列表 | 目录浏览工具 |
| `GuardedFilesystemBackend.upload_files / download_files` | 路径集合 | 批量结果 | 批量文件工具 |
| `GuardedLocalSandboxBackend.execute / aexecute` | `command` | 截断后的 stdout/stderr + 退出码 | shell 工具 |

约定：所有方法**都不抛业务异常**，失信与失败以文本结果返回（与 `deepagents` 后端协议一致），便于 agent 自纠。

## 对内接口（子模块内部）

| 接口 | 作用 |
|---|---|
| `WorkspacePathGuard.resolve_and_validate(op, path)` | 归一化路径并对照规则表裁决，返回可用绝对路径或被拒原因 |
| `WorkspacePathGuard.primary_root` | 主根目录，用于把用户给的相对路径挂到默认根上 |
| `PathAccessRule.matches` 语义 | 按 `pattern` + `operations` + `mode` 决定放行或拒绝，命中拒绝时携带 `reason` |
| `_resolve_path` | `GuardedFilesystemBackend` 内统一入口，先过守卫再落到父类实现 |
| `_strip_win_prefix` | 剥离 Windows 扩展长度前缀，保证跨平台路径比较一致 |
| `_utf8_safe_subprocess_run` | 以 UTF-8 且容错解码方式执行外部命令，避免 GBK 环境乱码 |
| `fallback_read_utf8` / `fallback_grep_utf8` | UTF-8 解码失败或二进制文件时的降级读取（grep 上限 500 条） |

## 契约注意事项

- `read` 与 `aread`、`write` 与 `awrite` 必须**语义等价**，否则同步/异步两条调用路径行为分裂。
- `execute` 的输出上限 `MAX_SHELL_OUTPUT_CHARS=24000` 是硬约定，超限即截断并标注，调用方不可假设拿到完整输出。
- 相关数据契约见 [[repos/infra/submodules/受控文件后端与路径安全/data-models]]，规则语义见 [[repos/infra/submodules/受控文件后端与路径安全/constrains]]。
