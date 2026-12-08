---
title: 工具、技能与 MCP 扩展 · 数据结构
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/tools/registry.py
  - sources/infra/skills/skill_loader.py
  - sources/infra/skills/catalog_loader.py
  - sources/infra/mcp/tool_provider.py
confidence: medium
status: active
---

# 数据结构

结论先行：三种来源（内置/技能/MCP）被统一成一种**工具描述结构**；技能另有自己的元数据结构（来自 `SKILL.md` frontmatter）。

## 统一工具结构

| 要素 | 语义 | 约束 |
|---|---|---|
| `name` | 工具标识 | 全局唯一，稳定不可随意改 |
| `description` | 面向模型的说明 | 简短、含适用场景与副作用 |
| 参数 schema | 可校验的入参定义 | 与执行体签名一致 |
| 执行体 | 同步/异步可调用 | 失败返回文本，不抛穿 |
| 来源标记 | 内置 / 技能 / MCP | 用于过滤与排障 |
| 依赖声明 | 需要的注入项（backend、配置） | 装配期满足 |

## 技能结构（SKILL.md）

| 要素 | 来源 | 语义 |
|---|---|---|
| 名称/描述 | frontmatter | 技能自我声明，用于发现与提示 |
| 触发条件/适用场景 | frontmatter | agent 何时该用它 |
| 正文 | Markdown body | 指导内容，按需注入上下文 |
| 关联文件 | 目录内其他文件 | 脚本/模板/参考，按引用加载 |
| 目录索引项 | catalog | 路径 + 元数据摘要，避免全量加载 |

要点：**frontmatter 是契约，正文是内容**。解析器只承诺处理 frontmatter 的字段语义，正文结构由技能作者负责。

## MCP 结构

| 要素 | 语义 |
|---|---|
| 服务配置 | 启动命令/地址/超时/环境 |
| 客户端句柄 | 连接生命周期持有者 |
| 远端工具清单 | 名称 + 描述 + 输入 schema |
| 桥接结果 | 转换后的统一工具结构 |

## 结构关系

```mermaid
classDiagram
    class ToolDescriptor
    class SkillMeta
    class McpServiceConfig
    class Registry
    SkillMeta --> ToolDescriptor : 可包装为工具
    McpServiceConfig --> ToolDescriptor : 远端工具桥接
    ToolDescriptor --> Registry : 聚合登记
```

跨仓视角：工具调用协议见 [[global/contracts/工具调用协议]]，技能装载协议见 [[global/contracts/技能装载协议]]。
