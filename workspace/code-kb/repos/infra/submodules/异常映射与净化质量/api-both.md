---
title: 异常映射与净化质量
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/exceptions.py:AgentBusinessError.error_code()
  - infra/exceptions.py:LowConfidenceIntentError.__init__()
  - infra/exceptions.py:StructuredOutputError.__init__()
  - infra/exceptions.py:ModelServiceUnavailableError.__init__()
  - infra/exceptions.py:KnowledgePipelineError.__init__()
  - infra/exceptions.py:SkillAccessDeniedError.__init__()
  - infra/registry_exception_mapper.py:RegistryExceptionMapper.register_spec()
  - infra/registry_exception_mapper.py:RegistryExceptionMapper.register_specs()
  - infra/registry_exception_mapper.py:RegistryExceptionMapper.register_rule()
  - infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()
  - infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
  - infra/sanitization_pipeline.py:repair_raw_json_bytes()
  - infra/sanitization_pipeline.py:InputSanitizationPipeline.sanitize()
  - infra/sanitization_pipeline.py:InputSanitizationPipeline.asanitize()
  - infra/sanitization_pipeline.py:LenientJsonPayloadRepairer.repair_bytes()
  - infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate()
  - infra/quality_evaluator.py:TwoStageQualityEvaluator.register_rule()
confidence: high
status: active
---

# 接口：异常映射与净化质量
> 对外暴露三类入口：可抛出的业务异常族、把任意异常归一化为 `FailureContext` 的映射器、以及文本/字节净化与质量评分的协议实现。

## 对外接口

### 一、业务异常族（`infra.exceptions`）
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `AgentBusinessError.__init__` | `(message: str, error_code: str = "system.unknown_error", raw_output: Optional[str] = None, user_friendly_hint: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None) -> None` | 业务预期异常统一基类；天然满足 `ClassifiableErrorProtocol` | `message` 技术消息；`raw_output` 原始 LLM 输出；`metadata` 诊断字典（内部做浅拷贝，调用方后续改原字典不影响） | 异常实例 | [[repos/infra/architecture]] |
| `AgentBusinessError.error_code` / `.user_friendly_hint` | `@property -> str` / `Optional[str]` | 协议直通字段，供映射器零规则命中时直接读取 | — | 点分错误码 / 用户提示 | `protocols.recovery.ClassifiableErrorProtocol` |
| `AgentBusinessError.to_failure_metadata` | `() -> Dict[str, Any]` | 返回 metadata 的**副本**，防止下游污染异常对象 | — | 新字典 | 同上 |
| `LowConfidenceIntentError` | `(intent: str, confidence: float) -> None` | 意图置信度过低，触发澄清反问 | `intent` 原文、`confidence` 浮点（消息中按 `:.2f` 格式化） | 异常，`error_code="intent.low_confidence"` | — |
| `StructuredOutputError` | `(message: str, raw_output=None, schema_name=None, metadata=None) -> None` | 结构化输出解析/Pydantic 校验失败 | `schema_name` 合并进 metadata（外层同名键可覆盖） | `error_code="output.format_error"` | — |
| `ModelServiceUnavailableError` | `(message: str, status_code: Optional[int] = None, schema_name=None, is_rate_limit: bool = False) -> None` | 网关限流/不可用/超时统一异常 | `is_rate_limit` 决定码值与文案 | `model.rate_limited` \| `model.unavailable` | [[repos/infra/submodules/llm容灾适配/overview]] |
| `KnowledgePipelineError` | `(message: str, stage: str = "acquisition", user_friendly_hint=None, metadata=None) -> None` | 知识采集/组织/检索环节异常 | `stage` 参与码位拼接 | `knowledge.{stage}_error`；hint 缺省回填 message | — |
| `SkillAccessDeniedError` | `(agent_name: str, skill_name: str) -> None` | 技能越权访问 | 两个标识符写入消息与 metadata | `error_code="integration.skill_access_denied"` | — |

### 二、异常映射器（`infra.registry_exception_mapper`）
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `ExceptionMappingSpec` | 冻结 dataclass：`exc_types: Tuple[Type[BaseException], ...]`, `error_code: str`, `message_template: str = "[{exc_name}] {exc}"`, `user_friendly_hint: Optional[str]`, `formatter: Optional[Callable[[BaseException], str]]`, `metadata_extractor: Optional[Callable[[BaseException], Dict]]`, `static_metadata: Dict = {}` | 声明式映射规格（纯标准库，不引入框架依赖） | — | 不可变规格实例，可跨线程共享 | `protocols.recovery.ExceptionMapperProtocol` |
| `RegistryExceptionMapper.__init__` | `(*, default_category: str = "system.unknown_error", max_error_length: int = 1000, enable_sanitization: bool = True) -> None` | 构造映射器；参数全 keyword-only | — | 实例（内部 `_rules: list` 每个实例独立） | — |
| `register_rule` | `(rule: Callable[[BaseException], Optional[_MatchResult]]) -> RegistryExceptionMapper` | 注册底层自定义匹配函数，**按注册顺序**参与匹配；返回 self 支持链式 | 命中返回 `_MatchResult`，不命中返回 `None` | self | — |
| `register_spec` | `(spec: ExceptionMappingSpec) -> RegistryExceptionMapper` | 把一条声明式 Spec 包装成闭包规则注册；**不修改异常实例**（无 setattr） | Spec | self | — |
| `register_specs` | `(specs: Iterable[ExceptionMappingSpec]) -> RegistryExceptionMapper` | 批量注册，顺序即优先级 | Spec 序列 | self | — |
| `__call__` | `(exc: Exception, *, trace_id: str, failed_stage: str, target_schema_name: Optional[str] = None, user_query: Optional[str] = None, retry_count: int = 0, extra_metadata: Optional[Dict] = None) -> FailureContext` | 主入口：异常链遍历 → 匹配 → 脱敏截断 → 组装 FailureContext | 全 keyword-only 的追踪字段；`retry_count` 由调用方维护 | `FailureContext`，`raw_output` 缺失时沿链回填 | `schemas.recovery.FailureContext` |
| `DEFAULT_EXCEPTION_SPECS` | `Tuple[ExceptionMappingSpec, ...]`（9 条，顺序即优先级） | 开箱即用规格表：429 限流 → 超时族 → 上游不可用 → 输出截断 → Pydantic 校验 → 解析失败 → 400 参数超限 → 工作区越权 | — | 只读元组，供 `register_specs` 消费 | — |

### 三、净化与质量（`infra.sanitization_pipeline` / `infra.quality_evaluator`）
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `repair_raw_json_bytes` | `(raw_body: bytes) -> bytes` | 网关前置容错：**仅当标准 JSON 解码失败**时才把非法单反斜杠（如 `C:\Users`）转义为 `\\` | 原始字节；空字节直接原样返回 | 修复后字节（UTF-8，`errors="replace"`） | — |
| `InputSanitizationPipeline.__init__` | `(extra_steps: Optional[List[Callable[[str], str]]] = None) -> None` | 用 `RunnableLambda` 管道串接：剔除控制字符 → Windows 路径反斜杠转正斜杠 → `strip()`；`extra_steps` 追加在链尾 | 追加步骤列表 | 实例（`_chain` 不可变，构建后不修改） | `protocols.InputSanitizerProtocol` |
| `InputSanitizationPipeline.sanitize` | `(text: str) -> str` | 同步清洗；空字符串短路返回 `""` | — | 清洗后文本 | 同上 |
| `InputSanitizationPipeline.asanitize` | `async (text: str) -> str` | 异步版本，供 async 图调用 | — | 清洗后文本 | 同上 |
| `LenientJsonPayloadRepairer.repair_bytes` | `(raw_bytes: bytes) -> bytes` | 显式实现 `RawPayloadRepairerProtocol`，委托 `repair_raw_json_bytes` | 原始字节 | 修复字节 | `protocols.RawPayloadRepairerProtocol` |
| `TwoStageQualityEvaluator.__init__` | `(semantic_scorer: Callable[[ItemT], Awaitable[float]], *, min_valid_length: int = 15, text_extractor=_default_extract_text, routing_key_resolver=None, default_heuristic=None, heuristic_rules=None)` | 构造两级评估器；`min_valid_length < 0` 抛 `ValueError`；`_rules` 按实例隔离 | — | 实例 | `protocols.evaluation.QualityEvaluatorProtocol` |
| `register_rule` | `(key: Hashable, fn: Callable[[ItemT], Optional[float]]) -> TwoStageQualityEvaluator[ItemT]` | 链式注册关键字路由快筛规则 | 路由键 + 打分函数（返回 `None` 表示不裁决） | self | — |
| `evaluate` | `async (item: ItemT) -> float` | 长度拦截 → 路由规则 → 默认启发式 → 语义评分，各分支结果统一钳制 | 条目对象（或直接 str） | `[0.0, 1.0]` | 同上 |

## 调用方
- **本仓**：[[repos/infra/submodules/llm容灾适配/overview]]（消费 `__call__` 产出的 `FailureContext` 做重试/切换决策）、模型适配层（`StructuredOutputError`/`ModelServiceUnavailableError` 的抛出方）、知识采集与检索链（`KnowledgePipelineError` + `sanitize`/`evaluate`）、技能与 MCP 扩展（`SkillAccessDeniedError`）。
- **入口再导出**：`infra/__init__.py` 的 `__all__` 对外暴露 6 个异常类，是本子模块唯一被仓外直接 import 的名字面。
- **跨仓**：经 `FailureContext` 契约向下游执行节点流通；无独立外部契约页。

## 相关页面
- [[repos/infra/overview]]（仓级定位与子模块索引）
- [[repos/infra/architecture]]（分层与协议归属）
