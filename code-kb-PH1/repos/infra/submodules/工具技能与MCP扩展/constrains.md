---
title: 工具、技能与 MCP 扩展 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/tools/registry.py:DEFAULT_TOOL_PACKAGES
  - sources/infra/skills/skill_loader.py
  - sources/infra/mcp/client_manager.py
confidence: medium
status: active
---

# 约束

结论先行：工具层的约束围绕**可控扩张**与**不阻断装配**：加工具容易，控面困难；外部依赖易挂，装配不能跟着挂。

## 强约束

1. 工具名全局唯一；同名冲突必须显式裁决（优先级或白名单），不允许"先导入者赢"。
2. 生产装配必须显式过滤工具集；依赖默认全集等同于默认全权。
3. 工具内部可预期失败返回结构化文本，不得抛异常穿越 agent 循环。
4. 技能 `SKILL.md` frontmatter 必需字段缺失时，该技能标记无效并跳过，不影响其他技能。
5. MCP 连接失败（超时、握手失败、服务崩溃）必须降级为"该源不可用"，不得让装配失败。

## 资源约束

| 约束 | 说明 |
|---|---|
| 工具数量 | 工具越多，模型选择越差、提示词越长；建议按场景裁剪到可控规模 |
| 工具描述长度 | 描述进提示词，需控制在数十字到百字 |
| 技能正文长度 | 正文进上下文，长技能需分节按需加载 |
| MCP 连接数 | 每个服务一个客户端，连接与进程都有成本，需复用与关闭 |
| 启动时延 | 发现 + 连接发生在启动期，需设超时上限 |

## 能力边界

- 不做工具级权限校验（在 backend 守卫与白名单两处完成）。
- 不做工具结果的语义校验（是否满足业务期望由模型/上层判断）。
- 不做 MCP 服务端的可靠性保障（重试仅限有限次数）。
- 不支持跨进程共享工具集（每进程独立发现）。

## 维护约定

- 新增工具：放进约定包 → 补描述与参数 schema → 确认默认是否可见（可能需要加白名单）→ 更新 [[repos/infra/api-surface]]。
- 新增技能：按 `SKILL.md` 规范写 frontmatter → 放入技能根目录 → 确认 catalog 索引到 → 校准上下文预算。

## 相关页面

- 装配顺序：[[repos/infra/submodules/工具技能与MCP扩展/state-transition]]
- 执行期约束：[[repos/infra/submodules/横切中间件链/constrains]]
