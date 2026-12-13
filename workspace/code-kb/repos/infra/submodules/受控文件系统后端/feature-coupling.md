---
title: 受控文件系统后端 · 特性耦合
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/filesystem.py
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/encoding_fallback.py
confidence: medium
status: active
---

# 特性耦合：受控文件系统后端
> 文件后端的正确性同时依赖路径守卫策略与编码降级策略，二者任一变化都会改变 agent 可见的文件世界。

## 耦合关系图

```mermaid
flowchart LR
    B([受控文件系统后端]) -- 直接调用 --> F1[权限守卫 WorkspacePathGuard]
    B -- 共享约定(工作区根) --> F2[本地沙箱后端]
    B -- 协议级耦合 --> F3[工具层文件类工具]
    B -- 共享状态(编码候选集) --> F4[输入清洗与 JSON 修复管道]
```

## 耦合的特性

- **权限守卫**：耦合点 = 校验入参与拒绝语义；后端保证"传入的是绝对路径"，守卫保证"绝对路径在边界内"。见 [[repos/infra/submodules/本地沙箱与权限守卫/overview]]。
- **本地沙箱后端**：耦合点 = 同一工作区根与同一守卫实例，两者对"合法工作区"的定义必须一致。
- **工具层文件工具**：协议级耦合——工具的参数（路径/内容）与后端返回的错误文本格式互相假设。
- **输入清洗管道**：耦合点 = 编码解码（清洗侧对非 UTF-8 字节的处理假设），见 [[repos/infra/submodules/输入清洗与JSON修复管道/overview]]（第 1 组主题）。

## 耦合方式

| 机制 | 说明 | 方向 |
|---|---|---|
| 直接调用 | 后端调用守卫做边界校验 | 后端 → 守卫 |
| 共享约定 | 工作区根、合法性定义 | 双向（两后端需同步） |
| 协议级耦合 | 工具参数与错误文案 | 双向 |

## 解耦边界与注意

- **牵连点**：改工作区根语义 → 文件后端、沙箱后端、守卫三处；改编码候选集 → 清洗管道与测试基线。
- **同步检查**：新增文件操作必须复用归一+校验两步，漏一步即出现越界写入（高风险）。
- **外部知识缺失**：工作区根的注入时机与是否随请求变化未确证（低置信度）。
