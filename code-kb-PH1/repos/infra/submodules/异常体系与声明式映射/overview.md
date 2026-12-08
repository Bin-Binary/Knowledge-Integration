---
title: 异常体系与声明式映射 · 子模块概览
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py:AgentBusinessError
  - sources/infra/registry_exception_mapper.py
  - sources/infra/default_exception_specs.py
confidence: medium
status: active
depends-on: []
---

# 异常体系与声明式映射

结论先行：`infra` 不靠 `try/except` 层层包裹来表达失败，而用**异常类型 + 声明式映射表**把任意异常翻译成稳定的 `error_code` 与可读消息。上层因此可以只面向"分类"编程，而不面向"具体异常类"编程。

## 定位与边界

- 三个顶层模块构成：`exceptions.py`（异常类型与分类协议）、`registry_exception_mapper.py`（映射引擎）、`default_exception_specs.py`（默认映射规则表）。
- 属于 `infra` 层，无第三方依赖，可被所有上层复用。
- 只负责"错误 → 分类 + 消息"的翻译；不负责重试、不负责 UI 呈现。

## 成员构成

| 文件 | 职责 | 关键符号 |
|---|---|---|
| `exceptions.py` | 业务异常基类与分类能力 | `AgentBusinessError`（满足分类协议） |
| `registry_exception_mapper.py` | 按规则把异常映射成规格化结果 | 映射器 + 规格结构（`ExceptionMappingSpec` 形态） |
| `default_exception_specs.py` | 内置默认规则表 | 常见错误码的默认规格 |

成员详页：[[repos/infra/submodules/异常体系与声明式映射/api-both]]｜[[repos/infra/submodules/异常体系与声明式映射/feature-coupling]]｜[[repos/infra/submodules/异常体系与声明式映射/state-transition]]｜[[repos/infra/submodules/异常体系与声明式映射/constrains]]｜[[repos/infra/submodules/异常体系与声明式映射/data-models]]

## 设计要点

1. **分类优先于类型**：映射结果是一个"错误分类 + 消息模板"的规格，而不是新的异常类。新增错误场景应**加规则**而非加异常类。
2. **规则表可覆盖**：默认规则表只兜底，上层可注册更具体的规则；匹配遵循"更具体优先"，避免通用规则吃掉专有错误。
3. **异常是数据**：映射后的结果能安全穿越边界（日志、API、模型上下文），因为它不含堆栈与敏感路径。
4. **与工具返回互补**：工具层把可控失败转成**结构化文本**返回给模型（不抛异常），只有不可控失败才抛异常并走映射。这条分界线在 [[repos/infra/submodules/异常体系与声明式映射/constrains]]。

## 依赖关系

- 被依赖方：[[repos/infra/submodules/受控文件后端与路径安全/overview]]（拒绝原因）、[[repos/infra/submodules/LLM容灾适配/overview]]（最终失败）、[[repos/infra/submodules/工具技能与MCP扩展/overview]]（工具异常出口）。
- 契约视图：错误码属于跨仓契约，见 [[global/contracts/工具调用协议]]。
- 所属仓库：[[repos/infra/overview]]
