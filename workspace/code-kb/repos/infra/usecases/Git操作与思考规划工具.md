---
title: Git操作与思考规划工具
type: repo-usecase
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/tools/git_tools.py
  - sources/infra/tools/think_tools.py
  - sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()
  - sources/infra/backends/permissions.py:WorkspacePathGuard
confidence: medium
status: active
entry-point:
  - sources/infra/tools/git_tools.py
  - sources/infra/tools/think_tools.py
domain:
  - 工具面
---

# Git操作与思考规划工具

**场景ID**: infra-UC-11
**模块**: `tools/git_tools.py`、`tools/think_tools.py`
**分类**: 查询（只读）+ 无副作用推理
**入口**: 受控 Git 工具集；思考/规划工具

> 结论先行：两类工具被刻意放在同一场景对照——**Git 工具有副作用面（但受守卫约束）**，**思考工具零副作用**。Git 工具以 9 个受控操作（状态/日志/差异等）暴露，全部走 P3 的路径守卫与沙箱；思考工具只做推理与规划，返回可被后续轮次消费的结论，不写任何外部状态。

## 业务流程概览

**流程列表**
1. 工具经 `@register_provider` 注册，装配期进入 `AggregatedToolRegistry`。
2. Git 工具调用：先经工作区守卫校验目标路径，再以受控子进程执行 git 命令，输出截断后返回。
3. 思考工具调用：无外部 IO，纯推理产出规划文本/中间结论。
4. 两类工具结果统一回到 agent 轮次循环。

**流程图**
```mermaid
graph TD
    A[工具注册 @register_provider] --> B[AggregatedToolRegistry]
    B --> C{工具类型}
    C -->|Git| D[WorkspacePathGuard 校验]
    D --> E[受控子进程执行 git]
    E --> F[输出截断返回]
    C -->|思考| G[纯推理, 零副作用]
    G --> H[返回规划结论]
    F --> I[回填 agent 轮次]
    H --> I
```

## 整体架构

```mermaid
sequenceDiagram
    participant A as agent 轮次
    participant TR as 工具注册表
    participant G as 守卫
    participant SH as 沙箱
    A->>TR: 调用 git_* 工具
    TR->>G: 路径校验
    G-->>TR: 放行
    TR->>SH: 执行 git 命令
    SH-->>TR: 输出(截断)
    A->>TR: 调用 think 工具
    TR-->>A: 规划结论(零 IO)
```

## 前置约束

**环境要求**
- 需可执行的 `git`；工作区须为有效仓库（否则 git 命令返回错误）。
- Git 工具受 P3 守卫与沙箱超时/截断约束。

**输入校验**
- Git 操作目标路径须在工作区内，越界被拒。
- 思考工具不接受任何写操作型参数。

## 详细业务流程

1. **工具注册与聚合** `[标签:照搬或调用]`
   - 操作: `sources/infra/tools/registry.py:AggregatedToolRegistry.build_from_catalog()`
2. **Git 受控执行** `[标签:照搬或调用]`
   - 操作: `sources/infra/tools/git_tools.py`
   - 分支: 路径越界 → 守卫拒绝；非仓库 → git 报错回灌
3. **思考/规划推理** `[标签:自由新增]`
   - 操作: `sources/infra/tools/think_tools.py`
   - 分支: 零副作用，不写盘、不发网络请求
4. **结果回填** `[标签:照搬或调用]`
   - 分支: 错误文本回灌模型，不抛穿（与 P3 一致）

## 输入输出

| 类型 | 字段 | 数据结构 | 来源 | 必填 | 约束 |
|---|---|---|---|---|---|
| 输入 | git 子命令参数 | `str` / `dict` | agent | 是 | 路径须在工作区 |
| 输入 | 思考主题 | `str` | agent | 是 | 无副作用 |
| 输出 | git 输出 | `str`（截断） | 沙箱 | — | 超时熔断 |
| 输出 | 规划结论 | `str` | 思考工具 | — | 供后续轮次消费 |

## 异常与边界

| 情形 | 行为 |
|---|---|
| 路径越界 | 守卫拒绝，错误文本回灌 |
| 非 git 仓库 | git 命令报错回灌 |
| 命令超时 | 熔断 |
| 思考工具被要求写文件 | 契约禁止（应改用受控文件工具） |

## 相关页面

- 流程追踪表：[[repos/infra/candidate-flow]]（行 23、24）
- 上游 submodule：[[repos/infra/submodules/工具自发现注册/overview]]
- 相关场景：[[repos/infra/usecases/受控文件与Shell命令执行]]、[[repos/infra/usecases/工具技能与MCP能力供给]]、[[repos/infra/usecases/装配并执行受控子智能体]]
