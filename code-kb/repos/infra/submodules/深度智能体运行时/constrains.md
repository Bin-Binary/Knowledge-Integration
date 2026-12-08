---
title: 深度智能体运行时
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py
  - sources/infra/deepagent/factory.py
  - sources/infra/deepagent/runner.py
  - sources/infra/deepagent/subagents.py
  - sources/infra/deepagent/middlewares/registry.py
confidence: medium
status: active
---

# infra 设计约束与规格
> 最不可违反的底线：工作节点配置必须冻结、工具名不得侵入 DeepAgents 保留命名空间、中间件链必须完整可解、子智能体不得越权获得写盘工具；否则装配期即失败或运行期静默降权。

## 设计原则与约束缘由
- 冻结配置（`frozen=True`）：`DeepWorkerSpec` 是跨主图/子图共享的只读契约，禁止运行期改写，避免并发装配下的隐性状态漂移。
- 声明式装配优于分支编排：中间件、子智能体、工具全部由配置+注册表驱动，工厂自身保持无状态。
- 编译期固化环境契约：AGENTS.md 与技能目录在构建时解析，保证同一图实例行为稳定（低置信度）。

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 3 |
| 功能特性约束 | [[#2. 功能特性约束]] | 5 |
| 业务规则约束 | [[#3. 业务规则约束]] | 5 |
| 规格约束 | [[#4. 规格约束]] | 6 |
| 硬件约束 | [[#5. 硬件约束]] | 0 |

## 1. 业务场景约束
| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅支持单体工作节点 + 内部子智能体 | 不提供多工作节点编排 | code:sources/infra/deepagent/factory.py:build_worker() | [[repos/infra/submodules/深度智能体运行时/overview]] |
| 可配置参数 | `enable_shell=False` 默认关闭 shell | 开启后 `shell_timeout_sec`（默认 60.0）生效 | code:sources/infra/deepagent/spec.py:DeepWorkerSpec | [[repos/infra/submodules/深度智能体运行时/api-both]] |
| 接口规格 | `run()` 触发懒编译，首次调用才装配 | 图实例缓存在实例字段，实例间不共享 | code:sources/infra/deepagent/runner.py:ensure_compiled() | [[repos/infra/flows/Worker装配与执行链/主干流程]] |

## 2. 功能特性约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 中间件链按名称查表装配 | 未注册链位即抛 `KeyError`，不留空位 | 启动即失败 | code:sources/infra/deepagent/middlewares/registry.py:build_pipeline() | — |
| 设计原则 | builder 返回 None 表示跳过该环 | 用于按 `enable_telemetry` 等条件裁减 | 无 | code:sources/infra/deepagent/middlewares/registry.py:build_pipeline() | — |
| 初始化恢复 | `checkpointer` 仅在 `local_interrupt_on` 非空时注入 | 无中断配置的图不可恢复会话 | 多轮中断状态丢失 | code:sources/infra/deepagent/factory.py:build_worker() | — |
| 场景级联 | 子智能体未声明 `tools` 时继承只读工具集 | 继承列表来自 `SUBAGENT_INHERITED_READONLY_TOOLS` | 子智能体无工具或权限过大 | code:sources/infra/deepagent/subagents.py:prepare_subagents() | — |
| 回退策略 | 异常三分支：中断上抛 / 已映射错误上抛 / 其余经 mapper 映射，无 mapper 则降级为 FAILED | `AgentResponse.status=FAILED` | 错误被吞、上层无法感知 | code:sources/infra/deepagent/runner.py:run() | — |

## 3. 业务规则约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 工具名不得与 DeepAgents 原生保留名重名 | 重名工具被剔除并告警，不报错 | 能力静默缺失 | code:sources/infra/deepagent/factory.py:_filter_non_conflicting_tools() | — |
| 业务逻辑 | `general-purpose` 子智能体自动补齐 | 已有同名则不再追加 | 重复节点 | code:sources/infra/deepagent/subagents.py:prepare_subagents() | — |
| 并发 | 中间件注册表为类级字典，无锁 | 注册应在 import 期完成 | 运行期注册竞态/覆盖 | code:sources/infra/deepagent/middlewares/registry.py:DeepAgentMiddlewareRegistry | — |
| 资源内存 | 输入历史仅取末 6 条，工具观测截断 2000 字符 | 控制上下文与轨迹体积 | 上下文膨胀、信息丢失 | code:sources/infra/deepagent/runner.py:_build_input_messages() | — |
| 取舍缺陷 | `backup_model` 参数保留未使用 | 容灾已下沉至 `ResilientChatModel` | 误以为传入即生效 | code:sources/infra/deepagent/factory.py:build_worker() | [[repos/infra/submodules/深度智能体运行时/feature-coupling]] |

## 4. 规格约束
| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | 主图 `max_rounds` | 55 | 编译期固定 | 循环截断 | code:sources/infra/deepagent/factory.py:build_worker() | — | — |
| 容量 | 子图 `max_rounds` | 8 | 编译期固定 | 循环截断 | code:sources/infra/deepagent/subagents.py:build_worker_middlewares() | — | — |
| 容量 | `recursion_limit` | 80 | 运行时可配（spec） | LangGraph 抛递归上限异常 | code:sources/infra/deepagent/spec.py:DeepWorkerSpec | — | — |
| 容量 | `in_task_keep_recent` | 12 | 运行时可配 | 压缩保留窗口 | code:sources/infra/deepagent/spec.py:DeepWorkerSpec | — | — |
| 性能 | shell 超时 | 60.0 秒 | 运行时可配 | 命令被杀 | code:sources/infra/deepagent/spec.py:DeepWorkerSpec | — | — |
| 容量 | 输入历史窗口 | 6 条消息 | 编译期固定 | 更早历史丢弃 | code:sources/infra/deepagent/runner.py:_build_input_messages() | — | — |

## 5. 硬件约束
（本子模块为纯软件运行时，无硬件相关约束。）

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 新增/改名中间件链位 | `DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER`、所有 `middleware_order`、注册时机 | 设计原则/并发 | [[repos/infra/submodules/深度智能体运行时/feature-coupling]] |
| 新增工具 | 是否重名 `DEEPAGENTS_RESERVED_TOOL_NAMES`、子智能体继承白名单 | 业务逻辑 | [[repos/infra/submodules/深度智能体运行时/api-both]] |
| 改 `DeepWorkerSpec` 字段 | frozen 约束、主图/子图装配分支、调用方构造点 | 规格 | [[repos/infra/submodules/深度智能体运行时/data-models]] |
| 改 `backend_profile` 语义 | `effective_ws` 派生、技能目录、AGENTS.md 加载 | 场景级联 | — |

## 约束影响的页面
- 业务/功能场景约束 → [[repos/infra/flows/Worker装配与执行链/主干流程]]
- 业务规则与规格约束 → [[repos/infra/submodules/深度智能体运行时/data-models]]
