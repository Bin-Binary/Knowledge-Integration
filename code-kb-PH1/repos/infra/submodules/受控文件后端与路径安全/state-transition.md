---
title: 受控文件后端与路径安全 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend._resolve_path
confidence: medium
status: active
---

# 状态迁移规则

结论先行：本子模块没有长期驻留的对象状态机，唯一值得建模的是**一次路径裁决的生命周期**——从原始入参到放行/拒绝终态。把它写清楚，才能解释"为什么同一个路径有时能写有时不能"。

## 状态定义

| 状态 | 语义 | 位置 |
|---|---|---|
| `RAW` | 调用方给的原始路径（可能含 `..`、`~`、盘符前缀、相对路径） | 入参 |
| `NORMALIZED` | 已剥离 Windows 长路径前缀、展开相对路径 | `_strip_win_prefix` / `_resolve_path` |
| `ANCHORED` | 已挂到 `primary_root` 或命中的 `allowed_roots` 上，成为绝对路径 | `WorkspacePathGuard.primary_root` |
| `ALLOWED`（终态） | 命中放行规则，返回绝对路径给后端执行 | `resolve_and_validate` 返回 |
| `DENIED`（终态） | 命中拒绝模式或规则未覆盖该操作 | 返回结构化拒绝原因 |

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> RAW
    RAW --> NORMALIZED: 去前缀/规范化
    NORMALIZED --> DENIED: 命中 DEFAULT_DENIED_PATTERNS
    NORMALIZED --> ANCHORED: 挂载到 root
    ANCHORED --> ALLOWED: 规则表放行
    ANCHORED --> DENIED: 越界/操作未授权
    ALLOWED --> [*]
    DENIED --> [*]
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| `RAW` | `NORMALIZED` | 任何操作入口 | 归一化，剥离 `\\?\` 等前缀，解析 `..` |
| `NORMALIZED` | `DENIED` | 文件名命中 `DEFAULT_DENIED_PATTERNS`（`.env*`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`.git/*`） | 提前短路，不触碰磁盘 |
| `NORMALIZED` | `ANCHORED` | 路径为相对路径 | 拼接 `primary_root` |
| `ANCHORED` | `DENIED` | 解析结果不在 `allowed_roots` 任一子树内（含软链逃逸） | 返回越界原因 |
| `ANCHORED` | `ALLOWED` | 存在 `PathAccessRule` 覆盖该 `FileOperation` 且 `mode` 为放行 | 返回绝对路径 |
| `ANCHORED` | `DENIED` | 无规则覆盖（默认拒绝优先于默认放行） | 返回未授权原因 |

## 迁移优先级与冲突

- **拒绝优先**：先查拒绝模式，再查放行规则。同一路径既命中白名单又命中黑名单时，黑名单赢——这是有意的失败安全设计（fail-safe）。
- **单次裁决、无缓存**：每次调用重新解析，避免工作区目录被替换后守卫仍按旧 inode 放行。
- **并发无互斥**：守卫无锁，因为裁决本身无共享可变状态；真正的写冲突由文件系统与上层串行化承担。
- **终态唯一**：`ALLOWED` 之后不再二次校验（例如不检查写入前文件是否被替换），这是已知窗口，见 [[repos/infra/submodules/受控文件后端与路径安全/constrains]]。
