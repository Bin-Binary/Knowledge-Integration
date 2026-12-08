---
title: 工具、技能与 MCP 扩展 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/tools/registry.py
  - sources/infra/skills/skill_loader.py
  - sources/infra/mcp/tool_provider.py
confidence: medium
status: active
---

# 对外与对内接口

结论先行：对 agent 只有**一个接口**——工具调用（名称 + 参数 → 文本/结构化结果）。所有差异（内置/技能/MCP）都在装配期被抹平。

## 对外接口

| 接口 | 形态 | 说明 |
|---|---|---|
| 工具调用 | 工具名 + 参数 → 结果 | 对 agent 同构；工具名是稳定标识 |
| 工具集聚合（装配期） | 给定包列表与过滤条件 → 工具列表 | 由 `build_worker` 调用 |
| 技能装载 | 给定技能根目录 → 技能元数据与正文 | 输出可注入 prompt 或包装为工具 |
| MCP 工具桥接 | 给定服务配置 → 工具列表 | 连接失败降级，不阻断装配 |

## 对内接口

| 接口 | 作用 | 契约 |
|---|---|---|
| 工具协议（`ToolProtocol` 形态） | 工具必须具备的名称/描述/参数 schema/执行体 | 名称唯一；描述面向模型可读；参数 schema 可校验 |
| 注册/发现 | 扫描包内工具并登记 | 幂等：重复发现结果一致；同名冲突需显式优先级 |
| 参数注入 | 把运行期依赖（backend、配置）注入工具 | 工具声明所需依赖，装配期满足 |
| 可见性过滤 | 按名字/标签/白名单裁剪 | 过滤结果确定且可解释 |
| 技能解析 | frontmatter + 正文 + 关联资源 | 缺字段给默认值，非法 frontmatter 报可读错误 |
| MCP 客户端管理 | 建连、工具列举、调用、关闭 | 超时与重连有限；异常不穿透到装配期 |

## 契约要点

1. **工具名即 API**：改名等于破坏 agent 提示词与历史回放，需谨慎；建议加别名过渡。
2. **描述即提示词**：工具描述直接进入模型上下文，需写明适用场景与副作用，长度克制。
3. **错误不抛穿**：工具内部失败返回结构化文本（含错误码与建议），只有不可控错误才抛。
4. **幂等优先**：只读工具应天然幂等；写工具需在描述中标明副作用。
5. **技能元数据稳定**：`SKILL.md` frontmatter 的字段是技能生态契约，扩字段需向后兼容。

## 相关页面

- 装载与冲突裁决：[[repos/infra/submodules/工具技能与MCP扩展/state-transition]]
- 工具与技能结构：[[repos/infra/submodules/工具技能与MCP扩展/data-models]]
