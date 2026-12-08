---
title: 用例 · 让 agent 安全地操作文件与执行命令
type: repo-usecase
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create
  - sources/infra/backends/permissions.py:WorkspacePathGuard.resolve_and_validate
  - sources/infra/backends/sandbox.py:GuardedLocalSandboxBackend.execute
confidence: high
status: active
---

# 用例：让 agent 安全地操作文件与执行命令

**角色**：需要 agent 读写工作区、或需要它跑构建/测试命令的应用方。
**目标**：让 agent 有真实文件能力，同时把"越权"挡在磁盘之外。
**前置**：明确工作区根目录；确认是否需要 shell。

## 主流程

1. 选定 backend 档位：只读知识库场景 `wiki_restricted`；临时任务 `ephemeral`；需执行命令 `local_sandbox`。
2. 调 `BackendFactory.create` 装配，传入工作区根、允许的根目录、额外规则、是否启用 shell 与超时。
3. 装配期把 backend 注入工具集与中间件链（路径归一、准入桥）。
4. agent 调用文件/命令工具；所有路径经 `WorkspacePathGuard.resolve_and_validate` 裁决后才落盘。
5. 拒绝时模型收到结构化原因（含建议），可自行纠正后重试。

## 关键判断点

| 判断点 | 建议 | 理由 |
|---|---|---|
| 是否开 shell | 能用文件工具解决就不开 | shell 是最大逃逸面 |
| 允许的根目录 | 只给必要子树 | 根越宽，风险越高 |
| 是否允许写 | 知识库场景应只读/追加 | 误删代价高 |
| 超时与输出上限 | 默认 60s / 24000 字符，按任务调 | 防长跑与爆窗 |

## 成功判据

- 正常路径：读、写、检索、编辑均在白名单内成功。
- 越权路径：`../`、绝对路径、`.git/`、`.env`、私钥文件均被拒绝且返回可读原因。
- shell 场景：超时被杀、超大输出被截断，模型仍可继续工作。

## 常见失败

| 现象 | 根因 | 处置 |
|---|---|---|
| 写文件"成功"但内容没变 | 工具用了虚拟路径之外的写法被归一 | 统一用工作区相对路径 |
| 读中文文件乱码 | 非 UTF-8 触发降级读取 | 让 agent 依据提示确认编码 |
| 命令找不到可执行文件 | shell 不可用或 PATH 受限 | 检查档位与 `find_bash_executable` |
| 用 shell 绕过守卫写文件 | 退化命令检测未覆盖该写法 | 补 `is_degenerate_file_write_command` 规则 |

## 相关页面

- 守卫与档位：[[repos/infra/submodules/受控文件后端与路径安全/overview]]
- 约束与残余风险：[[repos/infra/submodules/受控文件后端与路径安全/constrains]]
