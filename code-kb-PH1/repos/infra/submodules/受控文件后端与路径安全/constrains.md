---
title: 受控文件后端与路径安全 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/permissions.py:DEFAULT_DENIED_PATTERNS
  - sources/infra/backends/sandbox.py:MAX_SHELL_OUTPUT_CHARS
  - sources/infra/backends/sandbox.py:DEFAULT_SHELL_TIMEOUT_SEC
  - sources/infra/backends/encoding_fallback.py:fallback_grep_utf8
confidence: high
status: active
---

# 约束

结论先行：本模块的约束分三类——**安全不变量**（不可协商）、**资源上限**（可配置但有默认值）、**能力边界**（做不到什么）。改代码前先确认自己没踩不变量。

## 安全不变量

1. 任何文件操作都必须经过 `WorkspacePathGuard`，不允许出现"直接调父类实现"的旁路。
2. 默认拒绝：未命中任何 `PathAccessRule` 的操作视为拒绝，新增操作类型必须显式补规则。
3. 黑名单优先于白名单；黑名单至少覆盖 `.env`、`.env.*`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`.git/*`。
4. 拒绝以**结构化字符串**返回，不抛异常；上层不得依赖异常捕获做安全判断。
5. shell 侧必须做退化命令检测（`is_degenerate_file_write_command`），防止绕过文件守卫写盘。

## 资源上限

| 约束 | 值 | 位置 | 违反后果 |
|---|---|---|---|
| shell 输出上限 | `MAX_SHELL_OUTPUT_CHARS = 24000` | `backends/sandbox.py` | 超限截断，调用方拿到不完整输出 |
| shell 默认超时 | `DEFAULT_SHELL_TIMEOUT_SEC = 60.0` | `backends/sandbox.py` | 超时杀进程并返回超时结果 |
| grep 降级匹配上限 | `max_matches = 500` | `backends/encoding_fallback.py` | 结果截断，需缩小范围重查 |
| 二进制扩展识别 | `_BINARY_EXTS` 白/黑名单 | `backends/encoding_fallback.py` | 二进制文件走降级读取，不抛解码异常 |

## 能力边界（明确做不到）

- 不做写入前的内容语义校验（如"知识库只允许追加"的语义判断落在 `wiki_restricted` 规则层，而非内容层）。
- 不做跨进程文件锁；并发写由调用方或文件系统保证。
- 不提供"授权一次、长期有效"的能力令牌；每次调用独立裁决。
- 无法防住宿主机层面的竞态（symlink swap）：裁决与真正打开文件之间存在极短窗口，属已知残余风险。

## 平台相关约束

- Windows 下路径大小写不敏感、存在长路径前缀，`_strip_win_prefix` 是必需步骤。
- 外部命令统一以 UTF-8 容错解码（`_utf8_safe_subprocess_run`），不假设宿主代码页。

## 相关页面

- 规则的数据结构：[[repos/infra/submodules/受控文件后端与路径安全/data-models]]
- 裁决生命周期：[[repos/infra/submodules/受控文件后端与路径安全/state-transition]]
- 上线前的装配约束：[[repos/infra/submodules/DeepAgent运行时装配/overview]]
