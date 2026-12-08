---
title: infra 代码知识库
type: index
repo: global
created: 2026-12-08
updated: 2026-12-08
sources: []
confidence: high
status: active
---

# infra 代码知识库

## 知识库概览

本库是 **infra（LangGraph 应用基础设施层）** 的首轮代码知识库，共 97 页，按五视图（用例/逻辑/实现/运行/契约）组织。infra 本身不承载业务编排，它是被上层 `graphs`/`components` 依赖的「确定性大脑 + 受控特种兵」基座：向上提供 DeepAgents Worker 装配、模型容灾、受控文件与沙箱执行、工具/技能/MCP 扩展，向内用声明式规格收口异常与配置。读懂本库后，应能回答三类问题：Worker 如何装配与执行、一次模型/工具失败如何被降级与分类、Agent 的能力边界（能读哪、能跑什么、工具从哪来）。

## 系统叙事入口

- [[global/architecture/system-architecture]] — 分层、依赖方向、关键不变量的整体叙事
- [[repos/infra/overview]] — 仓库定位、职责边界、模块上下文
- [[repos/infra/architecture]] — 目录结构、构建体系、核心模块路由表
- [[global/architecture/coverage]] — 覆盖度、待接合边、已知盲区（先读再做影响分析）

## 用例视图

- [[global/usecases/受控Agent任务执行]] — 上层如何借 infra 跑一次受控 Agent 任务
- [[global/usecases/任务失败降级与上报]] — 失败如何被降级、分类、上抛
- 仓内场景：[[repos/infra/usecases/装配并执行受控任务]]、[[repos/infra/usecases/沙箱内读写与命令执行]]、[[repos/infra/repo-usecase]]

## 逻辑视图（域）

- [[global/domains/Agent运行时域]] — 装配、执行、扩展位
- [[global/domains/受控执行域]] — 路径校验、文件读写、沙箱命令
- [[global/domains/异常治理域]] — 错误码、映射规格、失败上下文

## 实现视图（子模块）

| 子模块 | 一句话职责 | 主锚 |
|---|---|---|
| 深度智能体运行时 | `DeepWorkerSpec` → 编译出可执行的 DeepAgents Worker | [[repos/infra/submodules/深度智能体运行时/overview]] |
| 模型适配与容灾 | 统一 chat model 适配 + 四段式策略管道降级 | [[repos/infra/submodules/模型适配与容灾/overview]] |
| 受控执行后端 | 路径护栏、编码降级、沙箱执行三种后端形态 | [[repos/infra/submodules/受控执行后端/overview]] |
| 横切治理中间件 | 洋葱式 Middleware 管道：守卫/遥测/上下文压缩/工具清洗 | [[repos/infra/submodules/横切治理中间件/overview]] |
| 异常体系与映射 | 异常 → 点分错误码 → 失败上下文 | [[repos/infra/submodules/异常体系与映射/overview]] |
| 工具与扩展注册 | `@register_provider` 聚合、MCP 桥接、SKILL 目录 | [[repos/infra/submodules/工具与扩展注册/overview]] |
| 可观测性与质量治理 | trace/埋点、输入清洗、输出质量评估 | [[repos/infra/submodules/可观测性与质量治理/overview]] |

## 运行视图（流程）

- [[repos/infra/flows/Worker装配与执行链/主干流程]] — 从 spec 到 `compile()` 的装配主线
- [[repos/infra/flows/模型调用容灾与降级/主干流程]] — 清洗 → 400 重试 → 主备切换 → 输出修复
- [[repos/infra/flows/异常映射与失败上下文/主干流程]] — 异常分类与上抛
- [[repos/infra/flows/受控文件读写与路径校验/主干流程]] — 三级路径校验后读写
- [[repos/infra/flows/沙箱命令执行与护栏/主干流程]] — 退化命令拦截、超时与输出截断
- [[repos/infra/flows/工具聚合与注册发现/主干流程]] — provider 扫描、注入与冲突裁决
- 流程全量清单与排序依据：[[repos/infra/candidate-flow]]

## 契约视图

- [[global/contracts/DeepWorkerSpec装配契约]] — 上层 ↔ infra 的唯一装配输入
- [[global/contracts/工具供给契约]] — ToolProvider / MCP / SKILL 的供给约定
- [[global/contracts/失败上下文契约]] — 失败事件的跨层载荷

## 速查

- 术语：[[repos/infra/glossary]]
- 对外接口面：[[repos/infra/api-surface]] ｜ 外部依赖：[[repos/infra/api-depend]]
- 数据模型：[[repos/infra/data-models]] ｜ 规格与开关：[[repos/infra/specifications]]
- 硬约束：[[repos/infra/constraints]] ｜ 资源画像：[[repos/infra/resource-analysis]]
- 人机接口面：[[repos/infra/human-interfaces]]

## 当前最该补充的三件事

1. 补齐 `FailureContext` 的定义与消费方证据（现为 `confidence: medium` 盲区）。
2. 补入上层 `graphs`/`components` 仓，接通 `DeepAgentWorkerRunner.run()` 的调用侧边。
3. 确认打包与依赖声明（`pyproject.toml`），使 `api-depend` 的版本级影响分析可校验。
