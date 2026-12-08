---
title: 异常体系与映射
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper._match_exception()
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper._sanitize_and_truncate()
  - sources/infra/deepagent/middlewares/bridge.py:map_deepagent_exception()
  - sources/infra/deepagent/middlewares/bridge.py:DeepAgentGuardMiddleware._raise_mapped_if_configured()
confidence: high
status: active
---

# 状态迁移规则：异常体系与映射
> 对象「单个异常」在映射管线中的阶段状态机：从被抛出，经分类、脱敏、上下文化，最终收敛为业务异常、ToolMessage 或原样上抛。

## 状态定义
- 对象：一次异常处理流程中的异常实例及其产物（`Exception → FailureContext → DeepAgentExecutionError`）。
- 状态：
  - `RAISED`（初态）：原始异常在业务/适配/工具层抛出。
  - `SELF_DESCRIBED`：异常链上首个满足 `ClassifiableErrorProtocol` 的节点被直通，直接取用其 error_code。
  - `MATCHED`：命中注册规则（`exception_mapping_spec`），得到 `_MatchResult`。
  - `UNMATCHED`：整条异常链无命中，退化到 `default_category=system.unknown_error`。
  - `SANITIZED`：错误文案经 `_SENSITIVE_PATTERN` 脱敏并按 `max_error_length=1000` 截断。
  - `CONTEXTED`：构造出不可变 `FailureContext`。
  - `WRAPPED`：包装为 `DeepAgentExecutionError` 并上抛（`raise mapped from exc`）。
  - `TOOL_TERMINAL`（终态）：`UnicodeError` 转为 `[TOOL_ERROR]` ToolMessage 回灌模型，不抛出。
  - `RERAISED`（终态）：`GraphInterrupt`/`Interrupt` 按类名原样 re-raise，不映射。
  - `RAW_PASSTHROUGH`（终态）：`exception_mapper` 为 `None` 时原样抛出。

## 状态机图
```mermaid
stateDiagram-v2
    [*] --> RAISED
    RAISED --> RERAISED: type().__name__ in (GraphInterrupt, Interrupt)
    RAISED --> SELF_DESCRIBED: 异常链节点 isinstance ClassifiableErrorProtocol
    RAISED --> MATCHED: 注册规则 exc_types 命中
    RAISED --> UNMATCHED: 全链遍历无命中
    RAISED --> TOOL_TERMINAL: awrap_tool_call 捕获 UnicodeError
    RAISED --> RAW_PASSTHROUGH: mapper 为 None
    SELF_DESCRIBED --> SANITIZED
    MATCHED --> SANITIZED
    UNMATCHED --> SANITIZED
    SANITIZED --> CONTEXTED: 组装 trace_id/failed_stage/category/metadata
    CONTEXTED --> WRAPPED: map_deepagent_exception
    WRAPPED --> [*]
    RERAISED --> [*]
    TOOL_TERMINAL --> [*]
    RAW_PASSTHROUGH --> [*]
```

## 迁移规则
| 从 | 到 | 触发条件 | 动作/副作用 |
|---|---|---|---|
| `RAISED` | `RERAISED` | `type(exc).__name__` 属于 `("GraphInterrupt","Interrupt")` | 直接 `raise`，保留图中断语义，不构造 FailureContext |
| `RAISED` | `SELF_DESCRIBED` | 异常链任一节点满足 ClassifiableErrorProtocol | 取 `error_code`/`user_friendly_hint`/`raw_output`/`to_failure_metadata()`，**优先于**注册规则 |
| `RAISED` | `MATCHED` | 按 `register_spec` 顺序遍历，`isinstance(exc, spec.exc_types)` 首个为真 | 执行 `formatter` 或 `message_template.format(exc_name, exc)`；合并 `static_metadata` + `metadata_extractor` 结果并剥离 `raw_output` 到顶层 |
| `RAISED` | `UNMATCHED` | 异常链（`__cause__`/`__context__`，含环检测）全部未命中 | 文案退化为 `[ExcName] msg`，category 为 `system.unknown_error` |
| `RAISED` | `TOOL_TERMINAL` | `awrap_tool_call` 内 `isinstance(exc, UnicodeError)` | 不抛出，返回带 `tool_call_id`/`name` 的 ToolMessage，提示缩小检索范围 |
| `RAISED` | `RAW_PASSTHROUGH` | `_raise_mapped_if_configured` 判定 `self._exception_mapper is None` | 不映射、不包装，原异常继续上抛 |
| `SELF_DESCRIBED`/`MATCHED`/`UNMATCHED` | `SANITIZED` | 进入 `_sanitize_and_truncate` | 命中 `sk-*`/`Bearer` 正则替换为 `[REDACTED]`；超 1000 字符末尾追加 `... [log_truncated]` |
| `SANITIZED` | `CONTEXTED` | 汇总 raw_output（spec 顶层或链上 `raw_output`/`llm_output`）与 metadata | 追加 `exception_class`，鸭子类型补 `http_status_code`/`finish_reason`/`status_code`/`is_rate_limit`，`user_friendly_hint` 落入 metadata |
| `CONTEXTED` | `WRAPPED` | `map_deepagent_exception` 收到非 DeepAgentExecutionError | 以 `failure_context.category` 作 error_code，metadata 含 hint；`raise mapped from exc` |
| `WRAPPED` | `WRAPPED` | 再次进入 `map_deepagent_exception` 且入参已是该类型 | 幂等短路，原实例返回，不重复映射 |

非法迁移防御：`SELF_DESCRIBED` 与 `MATCHED` 互斥且自描述优先，注册规则无法覆盖协议异常；`RERAISED`/`TOOL_TERMINAL` 为终态，不可再进入映射管线。

## 迁移优先级与冲突
- 优先级：`GraphInterrupt`/`Interrupt` 类名判定最先（在 try 外层第一行）→ 自描述协议直通 → 注册规则顺序 → `system.unknown_error` 兜底。
- 互斥：单次调用仅产生一个 `_MatchResult`，`_match_exception` 首个命中即返回；`_iter_exception_chain` 用 `visited` 集合按 `id()` 去重，防止 `__cause__` 环导致死循环。
- 终态：`WRAPPED`/`RERAISED`/`TOOL_TERMINAL`/`RAW_PASSTHROUGH` 进入后不再二次映射；并发竞争下最终一致状态由「最后一次成功映射的 category + trace_id」决定（低置信度，无锁，依赖中间件单次调用边界）。
