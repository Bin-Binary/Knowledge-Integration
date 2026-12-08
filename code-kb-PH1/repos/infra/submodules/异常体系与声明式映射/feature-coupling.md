---
title: 异常体系与声明式映射 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/registry_exception_mapper.py
  - sources/infra/default_exception_specs.py
  - sources/infra/exceptions.py:AgentBusinessError
confidence: medium
status: active
---

# 特性耦合

结论先行：异常映射表是典型的**隐性契约**——没有编译期约束，靠字符串与规则维护。任何新增错误场景若不补规则，就会静默退化为"未知错误"，这是本子模块最大的耦合风险。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 风险 | 同步动作 |
|---|---|---|---|
| 各层抛错点 | 抛出的异常类型/消息决定能匹配到哪条规则 | 高 | 新增抛错点必须回归映射结果 |
| 错误码消费方 | 上层按 error_code 做分支/告警/文案 | 高 | 错误码变更即破坏性变更 |
| 路径守卫 | 拒绝原因需虚拟化后再进消息 | 中 | 见 [[repos/infra/submodules/受控文件后端与路径安全/overview]] |
| 容灾策略 | 规格里的"可恢复性"驱动是否重试 | 中 | 与 [[repos/infra/submodules/LLM容灾适配/overview]] 对齐 |
| 观测 | 错误码是告警聚合维度 | 中 | 新增码需监控看板同步 |

## 强耦合详解

1. **抛错点 ⇄ 规则表**：规则以异常类型与消息特征匹配，改措辞会悄悄改分类。**规范：抛错消息里保留稳定前缀，不把变量放在开头。**
2. **规则顺序 ⇄ 匹配宽度**：宽匹配规则（如所有 `ValueError`）必须排在专有规则之后，否则专有错误被吃掉。
3. **error_code ⇄ 上层 UX**：错误码一旦被前端/告警规则引用即不可随意改名；新增用新码，弃用需保留映射。
4. **异常 vs 返回值**：工具内部的"可预期失败"（文件不存在、越权）应返回结构化文本，不该抛异常——否则模型无法自我纠正。这条边界被多处依赖，属跨模块约定。

## 反向依赖

- 依赖观测模块把 error_code 与 trace 关联，见 [[repos/infra/submodules/可观测性与向量检索/overview]]。
- 依赖工具注册表在工具出口统一收口，见 [[repos/infra/submodules/工具技能与MCP扩展/overview]]。
