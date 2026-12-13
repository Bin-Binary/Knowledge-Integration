---
title: 受控文件系统后端 · 数据结构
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

# 数据结构：受控文件系统后端

## 核心结构

| 结构 | 定义位置 | 作用 |
|---|---|---|
| 路径（归一化相对形式） | `filesystem.py` 内部 | 跨平台一致的文件标识 |
| 路径（工作区绝对形式） | `_resolve_path` 产出 | 交守卫校验的最终形态 |
| 解码候选集 | `encoding_fallback.py` | UTF-8 → GBK 等降级顺序 |
| 结构化错误文本 | 后端产出 | 回灌模型的失败描述 |

## 路径形态转换

```mermaid
flowchart LR
    A["模型原始路径<br/>(可能含盘符/反斜杠)"] --> B["_strip_win_prefix<br/>剥离前缀"]
    B --> C["_resolve_path<br/>工作区绝对路径"]
    C --> D["WorkspacePathGuard<br/>边界校验"]
    D --> E["IO 执行"]
```

## 关键形态

| 维度 | 说明 | 置信度 |
|---|---|---|
| 路径分隔符 | 归一为跨平台安全形式，Windows 差异内部消化 | 中 |
| 编码族 | UTF-8 优先，GBK 等作为降级 | 中 |
| 错误载体 | 纯文本（模型可读），非异常对象 | 高 |

## 约束与风险

- 归一化函数是安全边界的一部分，任何绕过（直接拼接字符串路径）都会破坏越界防护。
- 错误文本内容属对外可观测契约（模型依赖其可读性），改文案需回归。
- 候选编码与解析顺序未逐行核对，标 `confidence: medium`。
