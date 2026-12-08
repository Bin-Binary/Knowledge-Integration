---
title: Agent运行时域
type: domain
created: 2026-12-08
updated: 2026-12-08
repo: global
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/spec.py:extract_chat_models()
  - sources/infra/llm/protocols.py:ModelRecoveryStrategyProtocol
  - sources/infra/tools/registry.py:AggregatedToolRegistry.get_tools_for_agent()
confidence: high
status: active
---

# 业务域：Agent运行时域

> 负责把「一份声明式 Worker 配置」装配成一个可执行、带容灾与护栏的深度智能体运行时，并驱动单次任务的多轮「模型—工具」循环。边界止于**装配 + 单次运行**：节点间状态机编排与持久化属 `graphs`，业务工具的业务语义属 `components`。

## 核心概念
- **规格即唯一入参**：`DeepWorkerSpec` 是不可变（`frozen=True`）的 pydantic 模型，字段就是全部装配自由度——`worker_name`、`system_prompt`、`backend_profile`、`workspace_root`、`allowed_roots`、`extra_path_rules`、`enable_shell`、`shell_timeout_sec`、`skills_dirs`、`internal_subagents`、`local_interrupt_on`、`enable_telemetry`、`recursion_limit`、`enable_in_task_compaction`、`in_task_keep_recent`。缺省值即默认策略（`backend_profile="ephemeral"`、`recursion_limit=80`、`enable_shell=False`）；策略只能改规格，不能改运行时对象。
- **容灾不嵌套**：`extract_chat_models()` 对已是 `ResilientChatModel` 的入参原样透传，杜绝「容灾包容灾」的双层重试放大；非 `BaseChatModel` 直接 `TypeError`，不静默降级。
- **工具名白名单**：`DEEPAGENTS_RESERVED_TOOL_NAMES`（ls/read_file/write_file/edit_file/glob/grep/execute/task/write_todos）为框架保留名；子智能体仅继承 `SUBAGENT_INHERITED_READONLY_TOOLS` 只读集，保证降权而非提权。
- **恢复三段式**：输入清洗 → 输出自愈 → 模型驱动级恢复，分别由 `InputSanitizerProtocol`、`OutputPostProcessorProtocol`、`ModelRecoveryStrategyProtocol` 约束；`ModelRecoveryContext` 携带 `primary_call`/`backup_call`，允许改写 messages/kwargs 后重发。

## 实体与状态
- `DeepWorkerSpec`：唯一状态「冻结配置」；生命周期为构造 → 装配 → 只读引用。
- `ResilientChatModel`：{primary-healthy, backup-active, exhausted}，转移由策略的 `can_handle(ctx)` 决定。
- `DeepAgentWorkerRunner`：{未编译, 已编译（`_compiled_graph` 缓存）, 运行中, 失败}。
- `ModelRecoveryContext.attempt`：单调递增，是重试预算的唯一计数器，禁止旁路自增。

## 相邻域
- [[global/domains/受控执行域]] — 装配时必须注入受控后端与路径规则，否则读写即越界。
- [[global/contracts/工具供给契约]] — 运行时经 `ToolRegistryProtocol` 按 agent 名取工具，不自建工具清单。
- [[global/contracts/DeepWorkerSpec装配契约]] — 本域是上游规格的消费方。
- [[global/contracts/失败上下文契约]] — 运行失败统一翻译为可判定上下文后向上抛出。

## 实现该域的流程
- [[repos/infra/flows/Worker装配与执行链/主干流程]] — 规格到运行时的主链路。
- [[repos/infra/flows/模型调用容灾与降级/主干流程]] — 恢复策略在调用点的落位。
- [[repos/infra/flows/工具聚合与注册发现/主干流程]] — 工具集来源与优先级去重。
