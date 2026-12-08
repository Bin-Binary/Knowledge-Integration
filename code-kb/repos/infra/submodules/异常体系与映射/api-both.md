---
title: 异常体系与映射
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py:AgentBusinessError()
  - sources/infra/exceptions.py:KnowledgePipelineError()
  - sources/infra/registry_exception_mapper.py:RegistryExceptionMapper()
  - sources/infra/registry_exception_mapper.py:register_spec()
  - sources/infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
  - sources/infra/deepagent/middlewares/bridge.py:map_deepagent_exception()
confidence: high
status: active
---

# 接口：异常体系与映射
> 对外提供「结构化业务异常构造 + 声明式映射器调用 + 运行时统一收口」三类入口。

## 对外接口

| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `AgentBusinessError.__init__` | `(message: str, error_code: str = "system.unknown_error", raw_output=None, user_friendly_hint=None, metadata=None)` | 业务异常统一基类构造；点分码默认退化到 `system.unknown_error` | message 必填；metadata 内部 `dict` 浅拷贝，调用方后续改动不外溢 | 异常实例 | [[global/contracts/失败上下文契约]] |
| `.error_code` / `.user_friendly_hint` / `.to_failure_metadata()` | 只读属性 + 返回 `Dict[str,Any]` 快照 | 结构性满足 ClassifiableErrorProtocol（鸭子类型，不显式继承） | — | `str` / `Optional[str]` / metadata 副本 | 同上 |
| `LowConfidenceIntentError(intent, confidence)` | `(str, float)` | 意图置信度低于阈值 | 置信度按 0~1 浮点 | `intent.low_confidence`，携带 intent/confidence | 恢复策略澄清反问 |
| `StructuredOutputError(message, raw_output=None, schema_name=None, metadata=None)` | 关键字可选 | LLM 结构化输出解析/Pydantic 校验失败 | `schema_name` 合并进 metadata | `output.format_error` | 适配器统一抛出 |
| `ModelServiceUnavailableError(message, status_code=None, schema_name=None, is_rate_limit=False)` | 关键字可选 | 网关 429/5xx/超时防腐层异常 | `is_rate_limit` 决定码与文案 | `model.rate_limited` 或 `model.unavailable` | 模型网关契约 |
| `KnowledgePipelineError(message, stage="acquisition", user_friendly_hint=None, metadata=None)` | 关键字可选 | 知识库采集/组织/检索异常 | `stage` 参与码拼接 | 动态码 `knowledge.{stage}_error` | 知识流水线 |
| `SkillAccessDeniedError(agent_name, skill_name)` | `(str, str)` | 技能越权访问 | 双名称入 metadata | `integration.skill_access_denied` | 技能权限契约 |
| `ExceptionMappingSpec` | frozen dataclass：`exc_types/error_code/message_template/user_friendly_hint/formatter/metadata_extractor/static_metadata` | 声明式映射规格载体（纯标准库，无副作用） | `formatter` 与 `metadata_extractor` 为可选回调 | 不可变规格对象 | — |
| `RegistryExceptionMapper(default_category="system.unknown_error", max_error_length=1000, enable_sanitization=True)` | 关键字构造 `ExceptionMapperProtocol` | 异常标准化映射器 | 三个参数决定兜底码、截断长度、脱敏开关 | 实例 | [[global/contracts/失败上下文契约]] |
| `mapper.__call__(exc, *, trace_id, failed_stage, target_schema_name=None, user_query=None, retry_count=0, extra_metadata=None)` | 关键字强制传 trace_id/failed_stage | 映射单个异常为 FailureContext | 调用方须提供 trace_id；extra_metadata 覆盖同名键 | `FailureContext`（不可变） | [[global/contracts/失败上下文契约]] |
| `register_spec(spec)` / `register_specs(specs)` / `register_rule(fn)` | 链式返回 `self` | 注册声明式规格或自定义匹配函数；先注册先命中 | 规则顺序即优先级 | `self` | — |
| `map_deepagent_exception(exc, *, mapper, worker_name, user_query=None, extra_metadata=None)` | 函数 | 包装为 `DeepAgentExecutionError`；入参已是该类型时幂等短路 | worker_name 填入 failed_stage | `DeepAgentExecutionError` | — |
| `DeepAgentGuardMiddleware(worker_name, sanitizer=None, exception_mapper=None)` | 中间件构造 | `awrap_model_call`/`awrap_tool_call` 统一异常边界，`abefore_agent` 清洗最新 HumanMessage | `exception_mapper=None` 时不映射、原样抛出 | 中间件 | [[repos/infra/submodules/异常体系与映射/feature-coupling]] |

## 调用方
- [[repos/infra/flows/异常映射与失败上下文/主干流程]]：DeepAgent Worker 生命周期内由 `DeepAgentGuardMiddleware` 触发映射。
- [[repos/infra/submodules/异常体系与映射/overview]]：LLM 适配器与知识流水线抛出 `AgentBusinessError` 子类，由映射器自描述协议直通。
- [[repos/infra/submodules/异常体系与映射/overview]]：下游以 `FailureContext` 为恢复决策输入（低置信度）。
