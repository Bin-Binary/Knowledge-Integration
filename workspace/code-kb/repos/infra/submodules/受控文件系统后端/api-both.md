---
title: 受控文件系统后端 · 接口
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/filesystem.py
  - sources/infra/backends/encoding_fallback.py
confidence: medium
status: active
---

# 接口：受控文件系统后端
> 对外为「受控读 / 受控写 / 列目录」三类文件操作，全部经路径归一与边界校验。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| 受控读（read） | 后端方法（继承 deepagents filesystem backend 协议） | 读取工作区内文件内容 | 路径（模型原样给出）、可选范围 | 文本内容 / 结构化错误文本 | [[repos/infra/api-depend]] |
| 受控写（write） | 后端方法 | 写入/覆盖工作区内文件 | 路径、内容 | 成功标识 / 结构化错误文本 | [[repos/infra/api-depend]] |
| 列目录（list） | 后端方法 | 列出目录项 | 路径 | 条目列表 / 结构化错误文本 | — |
| `_strip_win_prefix` | 内部协议（受控边界内） | 剥离 Windows 盘符与冗余前缀 | 原始路径字符串 | 归一化相对路径 | — |
| `_resolve_path` | 内部协议 | 相对路径 → 工作区绝对路径 | 归一化路径 | 绝对路径（待校验） | — |
| `encoding_fallback` 解码 | 模块级函数 | 非 UTF-8 内容按候选编码重试 | 原始字节流 | 解码文本 | — |

## 错误语义（对外可观测）

| 场景 | 表现 | 消费方 |
|---|---|---|
| 路径越界 | 结构化错误文本回灌模型（不抛穿） | 模型自行纠偏 |
| 文件不存在 | 结构化错误文本 | 模型重试其它路径 |
| 解码失败 | 降级失败后结构化错误文本 | 模型/上游 |

## 调用方

- 工具层：[[repos/infra/submodules/工具自发现注册/overview]]（第 3 组主题，文件类工具）。
- 装配侧：[[repos/infra/submodules/运行时工厂与执行器/overview]]（`BackendFactory.create()` 选择本后端）。
- 边界策略：[[repos/infra/submodules/本地沙箱与权限守卫/overview]]（提供校验实现）。
