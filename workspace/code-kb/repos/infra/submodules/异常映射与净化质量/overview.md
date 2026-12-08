---
title: 异常映射与净化质量
type: overview
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/exceptions.py:AgentBusinessError.__init__()
  - infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
  - infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()
  - infra/sanitization_pipeline.py:InputSanitizationPipeline.sanitize()
  - infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate()
  - infra/__init__.py:__all__
confidence: high
status: active
depends-on:
  - infra/llm容灾适配
---

# infra / 异常映射与净化质量 子模块概览
> 本子模块是 infra 仓的「失败语义中枢 + 文本质量闸门」：把任意第三方异常标准化为可分类的 `FailureContext`，把脏文本/脏字节清洗为可安全上送或入库的载荷，并用两级策略对信息条目打分。
> 三条主线共享同一设计哲学——**声明式配置 + 协议自省 + 零副作用**，全部通过 Protocol 与外部解耦。
> 上下文边界：不含重试/降级决策（归 `llm容灾适配`），不含 `FailureContext`/`ClassifiableErrorProtocol` 定义（归 `schemas/recovery`、`protocols/recovery`）。

## 模块定义
异常映射与净化质量子模块负责实现 infra 仓中「业务异常体系定义、跨库异常到 `FailureContext` 的声明式映射、LLM 输入输出的文本与字节净化、以及信息条目的两级质量评估」四类职责，是上层 agent 在失败与脏数据场景下唯一的语义出口。

## 子模块上下文
本子模块位于 [[repos/infra/overview]] 的「可靠性 / 数据质量」横向支撑节点，被几乎所有纵向执行链依赖，但自身**不反向依赖任何业务子模块**。

```mermaid
graph TD
    Parent["infra 仓"] --> Self["本子模块: 异常映射与净化质量"]
    Self -->|被调用: 异常→FailureContext| L["兄弟子模块: llm容灾适配"]
    Self -->|被调用: sanitize/repair| A["兄弟子模块: 模型适配(adapters)"]
    Self -->|被调用: evaluate 打分| K["兄弟子模块: 知识采集与检索"]
    Self -->|被调用: SkillAccessDeniedError| S["兄弟子模块: 技能与 MCP 扩展"]
    A -->|异常上抛| L
```

- 与 [[repos/infra/submodules/llm容灾适配/overview]] 的关系最紧密：本子模块只**分类**，容灾子模块据此**决策**是否重试/切换/澄清。
- 通用架构定位与分层见 [[repos/infra/architecture]]。

## 模块职责与组织
```mermaid
graph TD
    E["exceptions: 业务异常族<br/>AgentBusinessError 及 5 个具象子类"] --> M["registry_exception_mapper: 映射器<br/>异常链遍历 + Spec 匹配 + 脱敏截断"]
    D["default_exception_specs: 默认规格表<br/>9 条按优先级排列的 Spec"] --> M
    M --> F["schemas.recovery.FailureContext<br/>（出参契约）"]
    SP["sanitization_pipeline: 净化管道<br/>字符级清洗 + 字节级 JSON 修复"] --> Q["quality_evaluator: 两级质量评估<br/>L1 规则快筛 → L2 语义评分"]
    SP --> Q
```

## 名词解释
- **FailureContext**：失败上下文出参契约，含 `trace_id`/`failed_stage`/`category`/`error_message`/`raw_output`/`metadata`，是容灾决策的唯一输入。
- **Spec（ExceptionMappingSpec）**：冻结 dataclass 形式的声明式映射规则，描述「哪些异常类型 → 哪个点分错误码 → 模板化消息 / hint / 元数据提取器」。
- **协议自省（Protocol 自省直通）**：若异常实例本身实现 `ClassifiableErrorProtocol`（`error_code`/`user_friendly_hint`/`to_failure_metadata()`），映射器跳过全部规则直接用其自描述信息，优先级最高。
- **点分错误码（dot-notation code）**：`model.rate_limited`、`output.validation_error`、`knowledge.acquisition_error` 形式的层级码，供下游做前缀聚合与策略路由。
- **两级评估（L1/L2）**：L1 为长度拦截 + 路由规则快筛（零 Token 消耗），L2 为异步语义评分，最终钳制到 `[0,1]`。

## 职责边界
**负责：**
- 业务异常族定义与点分错误码约定（`intent.*`/`output.*`/`model.*`/`knowledge.*`/`integration.*`/`system.unknown_error`）。
- 第三方异常（openai/httpx/pydantic/langchain/asyncio）到 `FailureContext` 的映射、异常链回溯、密钥脱敏与长度截断。
- 文本净化（控制字符剔除、Windows 路径规范化、空白裁剪）与网关原始字节的 JSON 容错修复。
- 信息条目质量评分（长度、规则、语义三档策略与分值钳制）。

**不负责：**
- 重试次数、退避、模型切换、澄清反问的触发时机（由 [[repos/infra/submodules/llm容灾适配/overview]] 负责，置信度：高）。
- `FailureContext`/`ClassifiableErrorProtocol`/`QualityEvaluatorProtocol` 等契约定义（由 `schemas/recovery`、`protocols/*` 负责，置信度：高）。
- 具体语义评分模型打分逻辑（由外部注入 `semantic_scorer` 回调用方负责，置信度：高）。
- 业务侧对 `user_friendly_hint` 的最终文案呈现与多语言（由调用方负责，置信度：中）。

## 依赖边界
| 依赖对象 | 依赖的功能 | 接口页链接 |
|---|---|---|
| openai SDK | `RateLimitError`/`APITimeoutError`/`InternalServerError`/`BadRequestError`/`LengthFinishReasonError`/`APIConnectionError` 类型识别 | [[repos/infra/api-depend]] |
| httpx | `TimeoutException`/`ConnectError` 类型识别 | [[repos/infra/api-depend]] |
| pydantic | `ValidationError.errors()` 结构化字段定位 | [[repos/infra/api-depend]] |
| langchain_core | `OutputParserException`、`RunnableLambda` 串接能力 | [[repos/infra/api-depend]] |
| protocols / schemas（仓内契约） | `ClassifiableErrorProtocol`、`ExceptionMapperProtocol`、`InputSanitizerProtocol`、`RawPayloadRepairerProtocol`、`QualityEvaluatorProtocol`、`FailureContext` | [[repos/infra/architecture]] |

## 相关流程
- [[repos/infra/submodules/异常映射与净化质量/api-both]]
- [[repos/infra/submodules/异常映射与净化质量/feature-coupling]]
- [[repos/infra/submodules/异常映射与净化质量/constrains]]
- [[repos/infra/submodules/异常映射与净化质量/data-models]]
