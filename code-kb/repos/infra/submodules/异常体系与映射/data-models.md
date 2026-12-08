---
title: 异常体系与映射
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py:AgentBusinessError
  - sources/infra/registry_exception_mapper.py:ExceptionMappingSpec
  - sources/infra/registry_exception_mapper.py:_MatchResult
  - sources/infra/deepagent/middlewares/bridge.py:DeepAgentExecutionError
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()
confidence: medium
status: active
---

# infra 数据模型（异常体系与映射）
> 本子模块核心管理对象：业务异常族、声明式映射规格、内部匹配结果、运行时异常载体，以及映射产出的失败上下文。

## 管理对象

### 管理对象说明
按「异常生产 → 映射配置 → 匹配中间态 → 运行时载体 → 失败上下文」五段职责划分管理对象，边界取「跨模块可见性 + 生命周期」：跨进程/跨模块传递的结构只保留 `AgentBusinessError` 与 `FailureContext`，其余为模块内私有中间态。（管理对象划分非唯一，此处依据 import 方向与 dataclass frozen 修饰推断，低置信度）

### 管理对象
| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| `AgentBusinessError` 及其子类族 | 业务层预期异常统一基类；天然满足 ClassifiableErrorProtocol | `error_code`、`user_friendly_hint`、`raw_output`、私有 `_metadata` | `__init__(message, error_code, raw_output, user_friendly_hint, metadata)`、`to_failure_metadata()` 返回 metadata 副本 |
| `ExceptionMappingSpec` | 声明式映射规格，`@dataclass(frozen=True)`，纯标准库数据契约 | `exc_types`、`error_code`、`message_template`、`user_friendly_hint`、`formatter`、`metadata_extractor`、`static_metadata` | 构造即注册输入；不可变，无 setter |
| `_MatchResult` | 模块私有匹配结果载体，替代对原始异常 `setattr` 篡改 | `error_code`、`message`、`user_friendly_hint`、`raw_output`、`metadata` | 仅由 `_match_exception` 构造，外部不可变 |
| `FailureContext` | 失败上下文不可变载体（定义在 schemas/recovery.py，本次未读取定义文件） | `trace_id`、`failed_stage`、`category`、`error_message`、`raw_output`、`target_schema_name`、`user_query`、`retry_count`、`metadata` | 由映射器一次性构造，仅读取 |
| `DeepAgentExecutionError` | DeepAgent 运行时标准化异常载体，继承 `AgentBusinessError` 并携带 `failure_context` | `failure_context`、`error_code`（=category）、`user_friendly_hint`（取自 metadata） | `__init__(failure_context)`；参与幂等短路判定 |

**断层说明（confidence: medium）**：`FailureContext` 的字段定义来自 `registry_exception_mapper.__call__` 的构造实参与 `DeepAgentExecutionError` 的读取点反推，未定位到 `schemas/recovery.py` 中的类定义文件；字段顺序、是否有校验器（如 `model_config`、默认值）以及是否 frozen 均待补。同样，`ClassifiableErrorProtocol`/`ExceptionMapperProtocol` 仅在 `protocols/recovery.py` 被 import，未读原文。

### 管理对象关系图
```mermaid
classDiagram
    class Exception
    class AgentBusinessError {
      +str error_code
      +str user_friendly_hint
      +str raw_output
      +to_failure_metadata()
    }
    class DeepAgentExecutionError {
      +FailureContext failure_context
    }
    class ExceptionMappingSpec {
      <<frozen dataclass>>
      +tuple exc_types
      +str error_code
      +str message_template
      +formatter
      +metadata_extractor
      +dict static_metadata
    }
    class _MatchResult {
      <<frozen dataclass>>
      +str error_code
      +str message
      +str raw_output
      +dict metadata
    }
    class FailureContext {
      +str trace_id
      +str failed_stage
      +str category
      +str error_message
      +metadata
    }
    class RegistryExceptionMapper {
      +register_spec()
      +register_rule()
      +__call__()
    }
    Exception <|-- AgentBusinessError
    AgentBusinessError <|-- DeepAgentExecutionError
    DeepAgentExecutionError --> FailureContext : 携带
    RegistryExceptionMapper --> ExceptionMappingSpec : 注册
    RegistryExceptionMapper --> _MatchResult : 产生
    RegistryExceptionMapper --> FailureContext : 构造
    _MatchResult ..> FailureContext : 字段映射
```

字段流转要点：`_MatchResult.raw_output` 由 `metadata_extractor` 结果中 `pop("raw_output")` 单独提升为顶层字段；`metadata` 在 `_build_metadata` 中按「matched.metadata → `user_friendly_hint` → 链上鸭子类型字段（`http_status_code`/`finish_reason`/`status_code`/`is_rate_limit`）→ `extra_metadata`」顺序合并，后者覆盖前者；`exception_class` 恒为 `模块名.类名`。相关规则见 [[repos/infra/submodules/异常体系与映射/state-transition]]，约束见 [[repos/infra/submodules/异常体系与映射/constrains]]。
