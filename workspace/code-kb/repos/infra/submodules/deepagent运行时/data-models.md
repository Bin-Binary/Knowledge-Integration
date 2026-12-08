---
title: deepagent运行时-数据模型
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/deepagent/spec.py:DeepWorkerSpec
  - infra/deepagent/spec.py:extract_chat_models()
  - infra/deepagent/middlewares/registry.py:MiddlewareBuildContext
  - infra/deepagent/runner.py:DeepAgentWorkerRunner._build_input_messages()
  - infra/deepagent/runner.py:DeepAgentWorkerRunner._extract_steps_and_answer()
  - infra/deepagent/subagents.py:prepare_subagents()
confidence: high
status: active
---

# 数据模型：deepagent运行时

> 核心模型 4 类：不可变配置 `DeepWorkerSpec`、编译上下文 `MiddlewareBuildContext`、子智能体规格字典（沿用上游协议），以及进出边界的 `RouteContext` → `AgentResponse`。

## `DeepWorkerSpec`（pydantic BaseModel，frozen）

| 字段 | 类型 | 含义 | 生效阶段 |
|---|---|---|---|
| `worker_name` | `str` | 工作节点标识，用于日志与图命名 | 编译期 |
| `system_prompt` | `str` | 主智能体静态提示 | 编译期固化 |
| `backend_profile` | `str` | 后端 profile 名，决定沙箱能力 | 编译期 |
| `allowed_roots` | 序列[str] | 文件工具可达目录白名单 | 编译期 → 运行期后端校验 |
| `recursion_limit` | `int` | 单次运行最大步数 | 运行期 config |
| `skills` / 技能目录相关字段 | 路径/名列表 | 技能快照来源 | 编译期 |
| `subagents` | 声明序列 | 内部子智能体定义 | 编译期 |
| `backup_model` | 模型句柄 | 兼容旧签名，**被显式丢弃** | 无效 |

> 不变量：实例创建后任何字段不可变；同一实例可被多 runner 复用（编译期只读）。

## `MiddlewareBuildContext`（dataclass）

| 字段（语义） | 作用 |
|---|---|
| `spec` | 只读配置快照 |
| `backend` | 后端实例句柄（tool_sanitizer/guard 需要） |
| `tools` | 编译期已过滤的工具集合 |
| `contract` | 渲染后的 `AGENTS.md` 契约文本 |
| `name_prefix` | 主链/子链命名前缀，避免中间件实例串扰 |
| `include_subagent_guard` | 是否挂子智能体守卫 |

> 作用：把「注册中心按名构建」所需的全部上下文一次性传入，注册表实现者无需再感知装配细节。

## 子智能体规格字典（`Dict[str, dict]`）

`prepare_subagents()` 产出，字段沿用 DeepAgents 子图规格：

| 键 | 值语义 |
|---|---|
| `name` / `description` | 子智能体标识与委派路由依据 |
| `system_prompt` | 原始提示 + 契约文本拼接（只读工具说明） |
| `tools` | 交集结果：声明工具 ∩ `SUBAGENT_INHERITED_READONLY_TOOLS` |
| `middlewares` | 独立洋葱链，`max_rounds=8` |

## 边界模型

| 模型 | 方向 | 结构要点 |
|---|---|---|
| `RouteContext` | 入 | 当前输入、用户/租户标识、会话 `thread_id` 等平台路由字段 |
| `AgentResponse` | 出 | `status`、`final_answer`、`steps[]`、错误信息 |
| `steps[]` 元素 | 出 | `tool`、`args`、`observation`；模型直答时以 `deepagent_direct_reply` 占位 |
| `Union[BaseChatModel, ...]` 消息 | 内部 | `_build_input_messages()` 组装 `HumanMessage`/历史消息（+RAG 系统侧注入） |

## 数据流

```
DeepWorkerSpec ──┐
ToolRegistry ────┼→ build_worker ──→ MiddlewareBuildContext ──→ CompiledStateGraph
SkillCatalog ────┤                                    │
AGENTS.md ───────┘                                    └→ 子智能体规格字典

RouteContext + history + rag_block → _build_input_messages → ainvoke → _extract_steps_and_answer → AgentResponse
```

## 关联

- [[repos/infra/overview]]、[[repos/infra/architecture]]、[[repos/infra/submodules/受控后端与沙箱/overview]]
- 字段级禁用规则见 [[repos/infra/submodules/deepagent运行时/constrains]]
