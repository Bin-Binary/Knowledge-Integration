---
title: DeepWorkerSpec 装配契约
type: contract
created: 2026-12-08
updated: 2026-12-08
repo: global
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/deepagent/spec.py:extract_chat_models()
confidence: high
status: active
contract-kind: rpc
producer:
  - graphs
  - components
consumer:
  - infra
version: v1
---

# 契约：DeepWorkerSpec 装配

> 进程内对象边界：上游将不可变配置对象交给运行时工厂，换回一个可执行的深度智能体。producer（编排/组件层）→ consumer（infra 运行时工厂）。请求方向单向，回执仅为运行时对象或异常。

## 消息/接口标识
- 入口方法：`DeepAgentRuntimeFactory.build_worker(spec: DeepWorkerSpec)`
- 类型定义：`infra.deepagent.spec.DeepWorkerSpec`（pydantic，`model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)`）
- 关联纯函数：`extract_chat_models(llm_client) -> (BaseChatModel, Optional[BaseChatModel])`，负责把模型包装成 `ResilientChatModel` 且不重复嵌套。

## Payload Schema
| 字段 | 类型 | 必填 | 取值范围 | 含义 |
|---|---|---|---|---|
| worker_name | str | 是 | 非空 | 运行时身份，兼作遥测与工具过滤键 |
| system_prompt | str | 是 | 任意文本 | 系统提示 |
| backend_profile | Literal | 否 | ephemeral / wiki_restricted / local_sandbox | 受控后端档位，默认 ephemeral |
| workspace_root | str? | 否 | 路径 | 工作区根 |
| allowed_roots | Tuple[str,...] | 否 | 路径元组 | 允许访问的根集合 |
| extra_path_rules | Tuple[PathAccessRule,...] | 否 | 规则元组 | 追加的允许/拒绝规则 |
| enable_shell | bool | 否 | 默认 False | 是否开放命令执行 |
| shell_timeout_sec | float | 否 | 默认 60.0 | 命令超时 |
| skills_dirs | Tuple[str,...] | 否 | 目录元组 | 技能目录 |
| internal_subagents | Tuple[Dict,...] | 否 | 子智能体定义 | 内部子智能体 |
| local_interrupt_on | Dict | 否 | 默认 {} | 中断点配置 |
| enable_telemetry | bool | 否 | 默认 True | 是否发遥测 |
| recursion_limit | int | 否 | 默认 80 | 循环深度上限 |
| enable_in_task_compaction | bool | 否 | 默认 True | 任务内上下文压缩 |
| in_task_keep_recent | int | 否 | 默认 12 | 压缩时保留最近条数 |

## Producer
[[repos/infra/submodules/深度智能体运行时/overview]] — 规格由此页面描述的装配链定义与校验；上游 `graphs`/`components` 按本表构造实例（具体调用点待 ingest，当前证据为 `repos/infra/overview` 的依赖方向）。

## Consumer
[[repos/infra/submodules/深度智能体运行时/overview]] — 工厂侧 `build_worker` 消费：建后端 → 取工具 → 装中间件 → 返回 runner；模型侧经 `extract_chat_models()` 归一。

## 接收方发现证据
- 显式构造器签名 `DeepAgentRuntimeFactory.build_worker()`（见 `repos/infra/overview` 的 sources）。
- `spec.py` 内的 `isinstance(llm_client, ResilientChatModel)` 分支即运行时对入参形态的硬校验。
- 冻结模型保证「接收方无法反向篡改配置」，因此无回调/ACK 协议。

## 使用该契约的流程
- [[repos/infra/flows/Worker装配与执行链/主干流程#跨边界]]
