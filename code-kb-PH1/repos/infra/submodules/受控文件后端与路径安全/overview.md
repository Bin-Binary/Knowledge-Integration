---
title: 受控文件后端与路径安全 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create
  - sources/infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate
  - sources/infra/backends/filesystem.py:GuardedFilesystemBackend
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend.execute
confidence: high
status: active
depends-on: []
---

# 受控文件后端与路径安全

结论先行：`infra/backends` 是 agent 触碰宿主机文件与 shell 的**唯一合法通道**。它把「路径解析 + 白名单裁决 + 编码降级 + 输出截断」四件事收敛到一层，上层只拿到已脱敏的字符串结果，越权行为被转换成结构化错误而非异常穿透。

## 定位与边界

- 在四层隔离中属于 `infra` 层：只依赖标准库与 `deepagents` 的 `BackendProtocol`，不认识 graph、业务与模型。
- 向内提供：文件读写/编辑/检索/shell 执行。
- 向外拒绝：绝对路径越界、符号链接逃逸、敏感文件（`.env`、私钥、`.git`）访问一律在守卫层拦下，不依赖调用方自觉。

## 成员构成

| 文件 | 职责 |
|---|---|
| `backends/permissions.py` | `WorkspacePathGuard`：路径解析归一 + 规则表裁决，核心入口 `resolve_and_validate` |
| `backends/filesystem.py` | `GuardedFilesystemBackend`：在标准文件后端外包一层守卫，覆盖同步/异步双套方法 |
| `backends/sandbox.py` | `GuardedLocalSandboxBackend`：受控 shell，超时 60s、输出上限 24000 字符 |
| `backends/encoding_fallback.py` | `fallback_read_utf8` / `fallback_grep_utf8`：非 UTF-8、二进制兜底 |
| `backends/factory.py` | `BackendFactory.create`：按 `BackendProfile` 三档装配 |

成员详页：[[repos/infra/submodules/受控文件后端与路径安全/api-both]]｜[[repos/infra/submodules/受控文件后端与路径安全/feature-coupling]]｜[[repos/infra/submodules/受控文件后端与路径安全/state-transition]]｜[[repos/infra/submodules/受控文件后端与路径安全/constrains]]｜[[repos/infra/submodules/受控文件后端与路径安全/data-models]]

## 关键设计点

1. **三档 profile 而非无限配置**：`ephemeral`（临时工作区）、`wiki_restricted`（知识库只读为主，附 `WIKI_THREE_STAGE_RULES` 三阶段规则）、`local_sandbox`（本地沙箱 + 可选 shell）。配置面收敛可审计。
2. **裁决与执行分离**：`WorkspacePathGuard` 只回答「这条路径对这个操作是否允许」，`GuardedFilesystemBackend` 负责真正落盘。安全规则改动不需要动后端实现。
3. **拒绝即数据**：越权返回结构化失败信息，agent 可自行纠正路径，而不是让异常直接炸掉 graph。

## 依赖关系

- 上游调用方：[[repos/infra/submodules/工具技能与MCP扩展/overview]] 中的文件类工具、[[repos/infra/submodules/DeepAgent运行时装配/overview]] 装配时注入的 backend。
- 横向配合：[[repos/infra/submodules/异常体系与声明式映射/overview]] 把拒绝原因映射成 `integration.path_access_denied` 等 error_code。
- 所属仓库：[[repos/infra/overview]]；分层约束见 [[repos/infra/architecture]]。
