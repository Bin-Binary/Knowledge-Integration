---
title: 受控文件后端与路径安全 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/permissions.py:PathAccessRule
  - sources/infra/backends/permissions.py:FileOperation
  - sources/infra/backends/factory.py:BackendProfile
confidence: high
status: active
---

# 数据结构

结论先行：本子模块只有 4 个真正的公共结构——`BackendProfile`（档位枚举）、`FileOperation`（操作枚举）、`PathAccessRule`（规则行）、以及工厂 kwargs 组成的装配参数。规则表的形状决定了安全策略的表达力。

## BackendProfile

- 类型：`Literal["ephemeral", "wiki_restricted", "local_sandbox"]`
- 语义：装配档位，决定默认根、规则集与 shell 可用性。
- 变更影响：加档必须同步工厂分支、规则集与文档。

## FileOperation

- 类型：`Literal["read", "write", "edit", "list", "search"]`
- 语义：规则裁决的最小粒度。注意 `list` 与 `search` 分开——浏览目录与全文检索可以有不同放行面。

## PathAccessRule

| 字段 | 类型 | 含义 |
|---|---|---|
| `pattern` | 路径/通配模式 | 匹配目标（相对根或文件名模式） |
| `operations` | `FileOperation` 集合 | 该规则覆盖哪些操作 |
| `mode` | 放行 / 拒绝 | 命中后的裁决方向 |
| `reason` | 字符串 | 拒绝时回传给 agent 的原因，直接面向用户可读性 |

设计要点：**一条规则表达「某模式 × 某些操作 × 裁决」三元组**，而不是分散的 allowlist/denylist 两份表；`reason` 使拒绝可解释，避免 agent 反复试错。

## 装配参数（工厂 kwargs）

| 参数 | 作用 |
|---|---|
| `workspace_root` | 主工作区根，`primary_root` 的来源 |
| `allowed_roots` | 额外允许的根（多工作区场景） |
| `extra_rules` | 追加 `PathAccessRule`，用于场景定制 |
| `enable_shell` | 是否装配 `GuardedLocalSandboxBackend` |
| `shell_timeout_sec` | 覆盖默认 60s 超时 |

## 常量表

| 常量 | 所在 | 内容 |
|---|---|---|
| `DEFAULT_DENIED_PATTERNS` | `permissions.py` | 敏感文件默认黑名单 |
| `WIKI_THREE_STAGE_RULES` | `permissions.py` | 知识库三阶段规则集 |
| `MAX_SHELL_OUTPUT_CHARS` | `sandbox.py` | 24000 |
| `DEFAULT_SHELL_TIMEOUT_SEC` | `sandbox.py` | 60.0 |
| `_BINARY_EXTS` | `encoding_fallback.py` | 二进制扩展识别表 |

## 结构关系

```mermaid
classDiagram
    class BackendProfile
    class PathAccessRule
    class WorkspacePathGuard
    class GuardedFilesystemBackend
    class GuardedLocalSandboxBackend
    BackendProfile --> WorkspacePathGuard : 选择规则集
    PathAccessRule --> WorkspacePathGuard : 被持有
    WorkspacePathGuard <-- GuardedFilesystemBackend : 前置裁决
    WorkspacePathGuard <-- GuardedLocalSandboxBackend : 前置裁决
```

上位定义见 [[repos/infra/api-surface]] 与 [[repos/infra/data-models]]。
