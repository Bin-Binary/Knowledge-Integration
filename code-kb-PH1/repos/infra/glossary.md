---
title: infra 术语表
type: glossary
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/README.md
  - sources/infra/deepagent/spec.py
  - sources/infra/llm/resilient_model.py
confidence: high
status: active
---

# 术语表

结论先行：本表的目的是消除同词异义——尤其 "backend"、"worker"、"middleware"、"strategy" 四个词在本仓有精确含义，跨仓沟通前请对齐。

## 核心术语

| 术语 | 本仓含义 | 易混淆点 |
|---|---|---|
| Worker | 一个被装配出来的 agent 执行单元（图 + 模型 + 工具 + 中间件） | 不是操作系统进程；也不是 LangGraph 的 node |
| `DeepWorkerSpec` | Worker 的声明式规格，frozen 不可变 | 不是配置文件的等价物，它是运行期对象 |
| Subagent（子智能体） | 由父 agent 派生的受限执行者，只继承只读工具子集 | 不等于"多个 agent 并行"，它是受控委派 |
| Backend | 受控的文件与 shell 执行底座 | 不是数据库后端，也不负责业务存储 |
| Profile | backend 的三档配置（`ephemeral` / `wiki_restricted` / `local_sandbox`） | 不是环境名（dev/prod） |
| Guard（守卫） | 路径裁决器 `WorkspacePathGuard` | 它不是 ACL 系统，无身份概念 |
| Middleware | 每次执行都会经过的横切钩子 | 不是 HTTP 中间件，只针对 agent 执行 |
| Strategy（恢复策略） | 模型容灾中的一步恢复动作 | 不是业务流程策略 |
| attempt | 一次模型调用的尝试计数 | 与"轮次（turn）"不同 |
| Skill | 以 `SKILL.md` 描述的、人类可维护的能力包 | 不是代码插件，正文是指导文本 |
| MCP | 外部工具服务协议，其工具被桥接为内部工具 | 不是内部工具的同义词 |
| Tool | agent 可调用的最小能力单元 | 名称为稳定契约 |
| error_code | 异常映射后的稳定分类标识 | 不是异常类名 |
| trace / session | 观测上下文维度：一次执行 / 一次会话 | 两者不是同一粒度 |
| Sink | 观测数据的落地端 | 不是日志库本身 |

## 分层术语（架构语境）

| 术语 | 含义 |
|---|---|
| 四层隔离 | `graphs / components / infra / protocol` 的分层依赖规则，本仓为 `infra` 层 |
| 依赖倒置（DIP） | 上层依赖抽象、infra 提供实现 |
| 正交横切 | 与业务无关、以中间件形式注入的能力 |

## 相关页面

- 仓库定位：[[repos/infra/overview]]
- 分层规则：[[repos/infra/architecture]]
