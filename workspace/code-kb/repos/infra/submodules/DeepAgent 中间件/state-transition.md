---
title: DeepAgent 中间件
type: submodule
created: 2026-12-10
updated: 2026-12-10
repo: infra
sources:
  - repos/infra/deepagent/middlewares/context_window.py:DeepAgentContextWindowMiddleware.awrap_model_call()
  - repos/infra/deepagent/middlewares/context_window.py:_extract_latest_todos()
  - repos/infra/deepagent/middlewares/telemetry.py:DeepAgentTelemetryMiddleware.abefore_agent()
confidence: high
status: active
---

# 状态迁移规则：DeepAgent 中间件
> 本子模块**没有源码级状态枚举字段**；真正有状态机的是"一次 `awrap_model_call` 内的轮次预算相位"——它由 `current_round` 与 `max_rounds` 的条件分支派生，是硬熔断、收口提醒、续推门禁三类动作的唯一裁决依据。另有一个弱状态：`write_todos` 检查点清单项的 `status`，它决定"能否交卷退场"。
>
> 读这一页的意义：**轮次相位的判定顺序决定了哪条规则先赢**，改 `if` 顺序或 `max_rounds` 取值都会改变智能体的收场方式。

## 状态定义

### 对象 A：模型调用轮次相位（`DeepAgentContextWindowMiddleware.awrap_model_call` 内派生）

对象不是持久化的对象字段而是**每轮重算的相位**：`current_round = 上下文中 AIMessage 条数 + 1`。

| 相位 | 判定条件 | 语义 | 备注入/终态 |
|---|---|---|---|
| `折叠轮`（常规） | `current_round <= max_rounds - 2`（或 `max_rounds is None`） | 只做历史折叠，工具完全可用 | 初态；`max_rounds=None` 时**唯一相位**（状态机退化） |
| `收口提醒轮` | `max_rounds >= 2 且 current_round == max_rounds - 1` | 折叠 + 注入 `[SYSTEM CHECKPOINT]` 提醒：立即 `memory__store_note`、必要时落盘、更新检查点 | 过渡态，工具仍可用 |
| `终轮熔断` | `max_rounds is not None 且 current_round >= max_rounds` | 追加 `[SYSTEM HARD STOP]` 并 **`tools=[]` 物理剥离工具**，强制交卷 | **终态**：本轮内不可迁出，且不再执行后续门禁 |
| `交卷完成` | 模型返回不含 `tool_calls` 的 `AIMessage`，且检查点全部完成或不存在 | 正常退场 | 终态 |

### 对象 B：检查点清单项（`write_todos` 的 `todos[]`）

| flag/字段组合 | 语义 | 是否合法 |
|---|---|---|
| `status == "completed"` | 该步已完成 | 合法 |
| `status == "in_progress"` | 进行中 | 合法（推断值，代码只判非 `completed`） |
| `status == "pending"` | 未开始（`_extract_latest_todos` 展示时用 `t.get("status", "pending")` 兜底） | 合法（推断值） |
| 缺失 `status` 或任意其它字符串 | 视为**未完成**，等价 `pending` | 合法但会被门禁拦下 |
| `todos` 列表不存在 / 提取失败 | 视为"未创建检查点"——门禁**直接放行** | 合法（原子单步场景） |

> 状态取值 `pending`/`in_progress`/`completed` 来自 `write_todos` 工具的 `todos` schema（工具由 DeepAgents 框架提供，本仓未定义）；本仓代码只硬编码 `completed` 判定与 `pending` 兜底展示，其余取值语义为推断（中置信度）。

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> 折叠轮: abefore_agent / 首轮 current_round=1
    折叠轮 --> 折叠轮: 模型发 tool_calls → 工具执行 → 下一轮(round+1 ≤ max_rounds-2)
    折叠轮 --> 收口提醒轮: round 递增到 max_rounds-1 (max_rounds≥2)
    折叠轮 --> 终轮熔断: round ≥ max_rounds (含 max_rounds≤1 的首轮直熔)
    收口提醒轮 --> 终轮熔断: round ≥ max_rounds
    终轮熔断 --> 交卷完成: tools=[] 后模型输出结论、tool_calls 被清空
    折叠轮 --> 折叠轮: 截断续推自环 finish_reason=="length"
    折叠轮 --> 折叠轮: 门禁拉回自环 存在未 completed 的 todos
    折叠轮 --> 交卷完成: 无 tool_calls 且 todos 空或全 completed
    收口提醒轮 --> 交卷完成: 无 tool_calls 且 todos 空或全 completed
    交卷完成 --> [*]
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| （初态） | 折叠轮 | `abefore_agent` 后首次 `awrap_model_call`，`current_round=1` | 执行 `compact_tool_messages`；若无需折叠则**不 override**（透传原 request） |
| 折叠轮 | 折叠轮（下一轮） | 模型返回带 `tool_calls` 的 `AIMessage`，工具/子智能体执行完成 | 中间早期 >500 字符的 `ToolMessage` 被替换为 200 字符摘要（保留 `tool_call_id`/`name`），头部锚点保留至首条 `HumanMessage`，尾部 `keep_recent=12` 条保真 |
| 折叠轮 | 收口提醒轮 | `current_round == max_rounds - 1` 且 `max_rounds >= 2` | 追加 `HumanMessage` `[SYSTEM CHECKPOINT]`（要求 `memory__store_note` 直写轨道一、必要时 `write_file`/`edit_file` 落盘、更新检查点）；`logger.warning` 记录 |
| 折叠轮 / 收口提醒轮 | 终轮熔断 | `current_round >= max_rounds` | 追加 `HumanMessage` `[SYSTEM HARD STOP]` + `request.override(..., tools=[])`；返回后**强制** `last_ai.tool_calls = []`；`last_ai.content` 为空时写入"已到达执行轮次上限…"兜底文案；**不进入**截断/门禁判定 |
| 终轮熔断 | 交卷完成 | 上一次 `handler` 返回 | 直接 `return stop_resp`（终态，无后续副作用） |
| 折叠轮 / 收口提醒轮（响应后） | 同行号自环（截断续推） | `enable_nudge=True`、`last_ai` 无 `tool_calls`、`response_metadata["finish_reason"] == "length"` | 以 `[*上次生效 messages, last_ai, nudge]` **再调用一次 `handler`**；nudge 提示"精简参数后继续" |
| 折叠轮 / 收口提醒轮（响应后） | 同行号自环（门禁拉回） | `enable_nudge=True`、无 `tool_calls`、`finish_reason != length`、`todos` 非空且存在 `status != "completed"` | 以 `[*messages, last_ai, nudge]` 再调 `handler`；nudge 列出最多 5 条未完成项并要求标 `completed` 后交卷；`logger.warning` 记录 `x/y` 完成度 |
| 折叠轮 / 收口提醒轮（响应后） | 交卷完成 | `enable_nudge=False`；或 `todos` 为空；或全部 `completed` | 直接返回响应（**允许早退**） |
| 任意（非法迁移防御） | — | 终轮熔断后模型仍试图调用工具 | 双重防御：`tools=[]`（模型侧不可见工具）+ `tool_calls=[]`（强制清空残留） |
| 任意（非法迁移防御） | — | 未创建 `write_todos` 检查点却想"门禁拉回" | 直接放行：无检查点视为原子单步，不注入 nudge，避免无限拉回 |

## 迁移优先级与冲突

**优先级（`if/elif` 自上而下的真实裁决顺序）：**

1. **终轮熔断**最高：`current_round >= max_rounds` 命中即 `return`，后续截断续推与检查点门禁**一律不执行**。
2. **收口提醒轮**次之：与熔断互斥（`== max_rounds-1` vs `>= max_rounds`）；`max_rounds == 1` 时该分支根本不成立（被 `max_rounds >= 2` 屏蔽），首轮直接熔断。
3. **截断续推**先于**检查点门禁**：`finish_reason == "length"` 分支独立 `return`，即使检查点未完成也按"截断"处理（两种 nudge 文案不同，且截断分支的 nudge 提示是"精简参数"，不催 `write_todos`）。
4. **正常交卷**最后兜底。

**互斥与并发：**

- 同一轮内可能发生**两次模型调用**（自环路径再调 `handler`）——成本与延迟翻倍，且 `telemetry._round_counter` 会多记 1 次（它统计的是 `awrap_model_call` 进入次数，不是相位）。
- 状态机本身无锁：`current_round` 由消息序列现场计算，天然按调用栈隔离；但 `telemetry._round_counter` 是**实例字段**，而 `DeepAgentWorkerRunner` 缓存编译后的图 → 同一实例被并发 `thread_id` 共享时计数串号、`abefore_agent` 的归零会互相覆盖（高置信度，代码可见；影响仅限遥测展示，不影响熔断）。
- `_keep_recent`/`max_rounds` 等在 `__init__` 固定，切面实例不可复用为"不同预算"的两套配置——要改只能重建图。

**终态：**

- 硬熔断是**本轮内不可迁出**的终态：熔断路径返回后不再有折叠、不再有门禁；`tool_calls` 被清空保证下游不会看到"要调工具却没有工具"的非法状态。
- 门禁拉回**没有次数上限**：只要模型反复提前收尾且检查点始终未标 `completed`，就会反复注入 nudge，直到轮次涨到 `max_rounds` 被硬熔断收口——即"熔断是门禁的最终一致收场"。

---

> **关联页**：轮次相位所读写的对象（消息窗口三区、检查点清单）见 [[repos/infra/submodules/DeepAgent 中间件/data-models]]；量化规格（`max_rounds` 55/14/10、`keep_recent` 12、门禁展示 5 条）与并发/取舍约束见 [[repos/infra/submodules/DeepAgent 中间件/constrains]]；"两套轮次口径不互校对"的成因与切面顺序耦合见 [[repos/infra/submodules/DeepAgent 中间件/feature-coupling]]；本子模块在仓内的定位与职责边界见 [[repos/infra/submodules/DeepAgent 中间件/overview]]。
