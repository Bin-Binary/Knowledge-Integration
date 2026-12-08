---
title: 受控后端与沙箱 功能耦合关系
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/backends/factory.py:BackendFactory.create()
  - infra/backends/filesystem.py:_resolve_path()
  - infra/backends/filesystem.py:_utf8_safe_subprocess_run()
  - infra/backends/sandbox.py:GuardedLocalSandboxBackend.execute()
  - infra/backends/encoding_fallback.py:fallback_grep_utf8()
confidence: medium
status: active
---

# 功能耦合关系

模块内部与外部存在 5 条强耦合链，修改任一环都需同步核对对端。整体分层见 [[repos/infra/architecture]]。

## C1 画像 → 守卫 → 后端（强耦合）

`BackendProfile` 的取值同时决定「用哪套规则」与「实例化哪个类」：`wiki_restricted` 拼 `WIKI_THREE_STAGE_RULES`，`local_sandbox` 不拼；`enable_shell` 再决定落到 `GuardedLocalSandboxBackend` 还是 `GuardedFilesystemBackend`。任何新增 profile 都必须在 `create()` 的 if 链与 `BackendProfile` 的 `Literal` 中成对出现，否则落入 `ValueError`。

## C2 三阶段规则 ↔ 知识库目录约定

`WIKI_THREE_STAGE_RULES` 用 `gold/*`、`gold/**`、`release/*`、`release/**` 四条 deny 规则表达「gold/release 只读、debug 可写」。这些 pattern 是**相对白名单根的 posix 路径**，因此与知识库实际目录命名强绑定——目录改名或新增阶段（如 `draft/`）必须先改此表，否则只读保护静默失效。规则语义详见 [[repos/infra/overview]] 的知识闭环章节。

## C3 虚拟路径 ↔ 白名单根

`GuardedFilesystemBackend._resolve_path` 在 `virtual_mode=True` 下把 `/a/b` 解释为 `cwd/a/b`，并在 `..` 与 `relative_to` 两处硬拦越界；`WorkspacePathGuard` 侧又把 `"a/b"` 与 `"/a/b"` 两种写法归一。两侧应保持「同一套相对路径」假设，否则会出现守卫放过而 `_resolve_path` 抛 `ValueError` 的不一致。

## C4 编码容错 ↔ 平台与第三方库

- `encoding_fallback` 仅在 `UnicodeError` 分支被触发，属于 `filesystem` 的私有降级路径，不对外暴露；其 grep 结果路径依赖调用方传入的 `clean_cwd`，与父类 `cwd` 强耦合。
- `filesystem.py` 在**导入期**对 `deepagents.backends.filesystem.subprocess` 做 monkeypatch（幂等、先备份 `_orig_da_subprocess_run`）。这使本模块与 `deepagents` 内部 `subprocess` 引用方式强绑定：一旦上游改为 `subprocess.Popen` 或换模块别名，UTF-8 注入即失效且无报错。
- `__init__.py` 落 `PYTHONUTF8` / `PYTHONIOENCODING`，`sandbox.py` 再补 `chcp 65001` 与子进程 `encoding="utf-8"`，三者是同一目标的三个层次。

## C5 沙箱执行 ↔ 守卫与 bash 探测

`execute` 的 `cwd` 直接取 `guard.primary_root`（而非 `self.cwd`），把权限边界与执行边界绑在同一根上；`_bash_bin` 在 `__init__` 期一次性 `which` 探测并缓存，路径失效不会热更新。`stdin=DEVNULL` 与 `timeout` 共同构成防挂起，输出再经 `max_output_chars` 截断。

## 耦合改动检查清单

1. 改 profile → 同步改 `Literal` + `create()` + 文档 `overview.md`。
2. 改目录命名 → 同步改 `WIKI_THREE_STAGE_RULES`。
3. 升级 `deepagents` → 回归编码 fallback 与 monkeypatch 生效性。
4. 改沙箱超时/输出上限 → 仅走构造参数，勿改模块常量默认语义。

相关约束见同目录 `constrains.md`；耦合的对端消费方见 [[repos/infra/submodules/deepagent运行时/overview]]。
