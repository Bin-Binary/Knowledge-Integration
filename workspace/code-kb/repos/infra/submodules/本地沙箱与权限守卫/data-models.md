---
title: 本地沙箱与权限守卫 · 数据结构
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/sandbox.py
  - sources/infra/backends/permissions.py:WorkspacePathGuard
confidence: medium
status: active
---

# 数据结构：本地沙箱与权限守卫

## 核心结构

| 结构 | 定义位置 | 作用 |
|---|---|---|
| 工作区根（workspace root） | 装配期注入 | 一切边界判定的基准 |
| 校验请求（路径 + 基准） | `permissions.py` | 守卫的输入形态 |
| 校验结论（放行 / 拒绝 + 原因） | `permissions.py` | 供后端决定是否执行 |
| 执行请求（命令、cwd、超时） | `sandbox.py` | 沙箱输入 |
| 执行结果（stdout/stderr、退出码、截断标记） | `sandbox.py` | 回灌模型的载体 |
| 后端模式枚举（filesystem / sandbox / memory） | `backends/factory.py` | 装配期裁决（低置信度：枚举名待核） |

## 执行数据流

```mermaid
flowchart LR
    A["命令 + cwd"] --> B["WorkspacePathGuard 校验 cwd/路径"]
    B -->|拒绝| E["结构化错误文本"]
    B -->|放行| C["bash 定位 + chcp 65001 + stdin=DEVNULL"]
    C --> D["子进程执行(超时熔断)"]
    D --> F["输出截断 + 反退化检查"]
    F --> G["结果文本回灌模型"]
```

## 关键形态

| 维度 | 说明 | 置信度 |
|---|---|---|
| 退出码语义 | 需与输出文本共同判断成功/失败 | 中 |
| 截断标记 | 输出裁剪需显式标注以免模型误判 | 中 |
| 模式枚举 | 三模式由工厂裁决 | 低 |

## 约束与风险

- 校验结论必须是显式结构（而非布尔），以便回灌时给出可读原因。
- 执行结果中 stdout/stderr 的分离与合并方式影响模型判断，改聚合方式需回归。
- 精确字段与枚举名未逐行核对，标 `confidence: medium`（部分 `low`），待 deep-dive 回写。
