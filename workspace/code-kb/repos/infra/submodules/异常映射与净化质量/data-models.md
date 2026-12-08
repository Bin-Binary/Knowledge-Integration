---
title: 异常映射与净化质量
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/exceptions.py:AgentBusinessError
  - infra/registry_exception_mapper.py:ExceptionMappingSpec
  - infra/registry_exception_mapper.py:_MatchResult
  - infra/registry_exception_mapper.py:RegistryExceptionMapper
  - infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
  - infra/sanitization_pipeline.py:InputSanitizationPipeline
  - infra/sanitization_pipeline.py:LenientJsonPayloadRepairer
  - infra/quality_evaluator.py:TwoStageQualityEvaluator
confidence: high
status: active
---

# 异常映射与净化质量 数据模型
> 本子模块的核心管理对象共 5 个：**业务异常族**、**映射规格（Spec）**、**内部匹配结果**、**映射器**、**净化/评估组件**；前两者是数据契约，后三者是有状态处理器。全部字段均为进程内对象，无持久化。

## 管理对象

### 管理对象说明
按「契约数据（不可变）／处理器（可变状态）」两种视角划分：`AgentBusinessError` 族与 `ExceptionMappingSpec`/`_MatchResult` 为纯数据载体；`RegistryExceptionMapper`/`InputSanitizationPipeline`/`TwoStageQualityEvaluator` 为持有注册表或管道链的处理器。此划分依据源码中 dataclass 冻结标记与「实例级 `_rules`」注释推断（低置信度：若按"容灾域"粗粒度聚合，也可把映射器与 Spec 表合并为一个管理对象）。

### 管理对象
| 名称 | 描述 | 可见属性 | 可见操作 |
|---|---|---|---|
| `AgentBusinessError`（业务异常族） | 业务层预期异常基类，天然满足 `ClassifiableErrorProtocol`；6 个具象子类各绑定一个点分码 | `error_code`（只读属性，点分码）、`user_friendly_hint`（只读属性，面向用户文案）、`raw_output`（公开字段，原始 LLM 输出）、`_metadata`（私有字典，构造时浅拷贝） | `to_failure_metadata()` 返回 metadata 副本；`args[0]` 为技术消息 |
| `ExceptionMappingSpec`（映射规格） | `@dataclass(frozen=True)` 声明式规则，描述「异常类型集合 → 错误码」 | `exc_types: Tuple[Type[BaseException], ...]`；`error_code: str`；`message_template: str = "[{exc_name}] {exc}"`；`user_friendly_hint: Optional[str]`；`formatter: Optional[Callable[[BaseException], str]]`；`metadata_extractor: Optional[Callable[[BaseException], Dict]]`；`static_metadata: Dict[str, Any]`（`field(default_factory=dict)`） | 无可变操作（冻结）；`formatter` 与 `message_template` 互斥优先——`formatter` 存在时忽略模板 |
| `_MatchResult`（内部匹配结果） | `@dataclass(frozen=True)` 私有载体，替代对异常实例的属性篡改 | `error_code`、`message`、`user_friendly_hint`、`raw_output`、`metadata` | 无（模块私有，不出 `registry_exception_mapper` 边界） |
| `RegistryExceptionMapper`（映射器） | 实现 `ExceptionMapperProtocol` 的有状态处理器，持有序规则列表 | `_default_category: str`（默认 `"system.unknown_error"`）；`_max_error_length: int`（默认 1000）；`_enable_sanitization: bool`（默认 `True`）；`_rules: list[ExceptionRule]` | `register_rule` / `register_spec` / `register_specs`（均返回 self）；`__call__(...) -> FailureContext`；私有 `_match_exception` / `_sanitize_and_truncate` / `_iter_exception_chain` / `_extract_raw_output` / `_build_metadata` |
| `InputSanitizationPipeline`（净化管道） | 实现 `InputSanitizerProtocol`，持不可变 `RunnableSerializable[str, str]` 链 | `_chain`（控制字符剔除 → Windows 路径规范化 → trim → extra_steps） | `sanitize(text)`、`asanitize(text)`（空输入短路为 `""`） |
| `LenientJsonPayloadRepairer`（字节修复器） | 实现 `RawPayloadRepairerProtocol` 的无状态对象 | 无实例状态 | `repair_bytes(raw_bytes) -> bytes` |
| `TwoStageQualityEvaluator`（质量评估器） | 实现 `QualityEvaluatorProtocol[ItemT]`，泛型，持实例级规则表 | `_semantic_scorer: SemanticScorerFn`；`_min_valid_length: int = 15`；`_extract_text: TextExtractorFn`；`_resolve_routing_key: Optional[RoutingKeyFn]`；`_default_heuristic: Optional[HeuristicRuleFn]`；`_rules: Dict[Hashable, HeuristicRuleFn]` | `register_rule(key, fn)` 返回 self；`async evaluate(item) -> float`；静态 `_clamp_score(score)` |

### 关键数据契约：`FailureContext`（外部，出参）
映射器唯一产出物，字段由 `schemas.recovery` 定义，本子模块负责填充：
| 字段 | 来源与规则 |
|---|---|
| `trace_id` / `failed_stage` | 调用方原样透传，不做变换 |
| `category` | 命中规则的 `error_code`，否则 `_default_category` |
| `error_message` | 匹配消息 → 脱敏（`sk-`/`Bearer` → `[REDACTED]`）→ 超 1000 字符截断并追加 `... [log_truncated]` |
| `raw_output` | 优先取 `_MatchResult.raw_output`，否则沿异常链找 `raw_output`/`llm_output` 属性 |
| `target_schema_name` / `user_query` / `retry_count` | 调用方透传 |
| `metadata` | `{exception_class: "module.Class"}` 起底 → 合并匹配元数据与 `user_friendly_hint` → 异常链 `setdefault` 补 `http_status_code`/`finish_reason`/`status_code`/`is_rate_limit` → `extra_metadata` 最终覆盖 |

### 关键数据契约：元数据键名（跨模块共享）
`status_code`、`is_rate_limit`、`finish_reason`、`schema_name`、`pipeline_stage`、`http_status_code`、`exception_class`、`user_friendly_hint` —— 这 8 个键是映射器与容灾层之间的隐式数据契约，见 [[repos/infra/submodules/异常映射与净化质量/feature-coupling]]。

### 管理对象关系图
```mermaid
classDiagram
    class AgentBusinessError {
        +str error_code
        +str user_friendly_hint
        +str raw_output
        -dict _metadata
        +to_failure_metadata() dict
    }
    class ExceptionMappingSpec {
        +Tuple exc_types
        +str error_code
        +str message_template
        +str user_friendly_hint
        +Callable formatter
        +Callable metadata_extractor
        +dict static_metadata
    }
    class _MatchResult {
        +str error_code
        +str message
        +str user_friendly_hint
        +str raw_output
        +dict metadata
    }
    class RegistryExceptionMapper {
        +str _default_category
        +int _max_error_length
        +bool _enable_sanitization
        +list _rules
        +register_spec(spec) self
        +register_rule(rule) self
        +__call__(exc, ...) FailureContext
    }
    class FailureContext {
        +str trace_id
        +str failed_stage
        +str category
        +str error_message
        +str raw_output
        +dict metadata
    }
    class TwoStageQualityEvaluator {
        +int _min_valid_length
        +dict _rules
        +register_rule(key, fn) self
        +evaluate(item) float
    }
    class InputSanitizationPipeline {
        +RunnableSerializable _chain
        +sanitize(text) str
        +asanitize(text) str
    }

    AgentBusinessError ..|> ClassifiableErrorProtocol
    ExceptionMappingSpec --> _MatchResult : 生产
    ExceptionMappingSpec ..> DEFAULT_EXCEPTION_SPECS : 组成元组
    RegistryExceptionMapper o-- ExceptionMappingSpec : 注册为闭包规则
    RegistryExceptionMapper ..> _MatchResult : 匹配产出
    RegistryExceptionMapper ..> FailureContext : 组装
    AgentBusinessError ..> RegistryExceptionMapper : 协议自省直通(优先于规则)
    InputSanitizationPipeline ..> TwoStageQualityEvaluator : 前置清洗
    TwoStageQualityEvaluator ..> FailureContext : 评分不影响失败分类
```

### 边界约定
- `_MatchResult` 为模块私有，**禁止**跨文件引用；外部只能观测 `FailureContext`。
- `ExceptionMappingSpec` 与 `_MatchResult` 均冻结，可作为缓存键或跨线程共享；处理器类（映射器/评估器）持有可变注册表，**不可**在运行期并发注册。
- 本子模块无数据库、无 TLV 同步结构、无持久化容量预算；相关规格见 [[repos/infra/submodules/异常映射与净化质量/constrains]]。

## 相关页面
- [[repos/infra/overview]]（仓级定位）
- [[repos/infra/architecture]]（分层与契约归属）
- [[repos/infra/submodules/异常映射与净化质量/overview]]
- [[repos/infra/submodules/异常映射与净化质量/api-both]]
- [[repos/infra/submodules/异常映射与净化质量/feature-coupling]]
- [[repos/infra/submodules/异常映射与净化质量/constrains]]
- [[repos/infra/submodules/llm容灾适配/overview]]
