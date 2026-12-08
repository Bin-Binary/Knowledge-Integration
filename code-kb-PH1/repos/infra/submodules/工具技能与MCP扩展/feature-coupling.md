---
title: 工具、技能与 MCP 扩展 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/tools/registry.py:DEFAULT_TOOL_PACKAGES
  - sources/infra/skills/catalog_loader.py
  - sources/infra/mcp/client_manager.py
confidence: medium
status: active
---

# 特性耦合

结论先行：工具层的耦合特征是**"隐式扩张 + 名字即契约"**：往包里加一个函数，第二天 agent 的能力就变了；改一个工具名，历史会话与提示词就会失配。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 风险 | 验证点 |
|---|---|---|---|
| 包扫描范围 | `DEFAULT_TOOL_PACKAGES` 决定自动发现边界 | 高 | 新包是否意外引入工具 |
| 子智能体白名单 | 只读子集限定子智能体可见工具 | 高 | 子智能体不得看见写工具 |
| backend 守卫 | 文件/Git 工具能力受后端上限约束 | 高 | 拒绝路径返回可读原因 |
| 提示词 | 工具名与描述进入模型上下文 | 中 | 改名/改描述需回归 agent 行为 |
| MCP 外部服务 | 服务端工具清单可变 | 中 | 服务不可用时装配仍成功 |
| 技能目录 | catalog 索引决定技能可发现性 | 中 | 加载失败给可读错误 |

## 强耦合详解

1. **自动发现 ⇄ 安全边界**：发现是"扫包"，因此任何被导入的包都可能贡献工具。安全上必须假设"未显式过滤 = 全部可见"，生产装配应显式白名单。
2. **工具名 ⇄ 提示词/回放**：工具名是模型决策依据，也是历史记录主键。重命名需同时考虑旧会话回放与旧提示词。
3. **技能正文 ⇄ 上下文预算**：技能正文会注入上下文，长技能直接吃掉窗口；技能体量应与裁剪阈值联动（见 [[repos/infra/submodules/横切中间件链/overview]]）。
4. **MCP ⇄ 生命周期**：MCP 客户端持有连接与进程，装配多次会重复建连；应复用客户端管理器而非每次新建。
5. **Git 工具 ⇄ 仓库路径**：Git 工具以工作区为根，路径参数同样经守卫归一，否则会出现"工具能读、后端不能读"的分裂。

## 反向依赖

- 依赖 [[repos/infra/submodules/异常体系与声明式映射/overview]] 统一工具错误文本格式。
- 依赖 [[repos/infra/submodules/可观测性与向量检索/overview]] 记录工具调用耗时与失败率。
