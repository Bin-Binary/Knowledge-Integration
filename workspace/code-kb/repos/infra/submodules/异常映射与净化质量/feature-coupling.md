---
title: 异常映射与净化质量
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/registry_exception_mapper.py:RegistryExceptionMapper._match_exception()
  - infra/registry_exception_mapper.py:RegistryExceptionMapper._sanitize_and_truncate()
  - infra/registry_exception_mapper.py:RegistryExceptionMapper._build_metadata()
  - infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS
  - infra/exceptions.py:AgentBusinessError
  - infra/sanitization_pipeline.py:InputSanitizationPipeline.__init__()
  - infra/quality_evaluator.py:TwoStageQualityEvaluator.__init__()
  - infra/__init__.py:__all__
confidence: high
status: active
---

# 特性耦合：异常映射与净化质量
> 本子模块与外部世界的耦合几乎全是**契约级（Protocol）耦合**与**错误码字符串耦合**，而非直接调用耦合；改点分码或改清理正则会在看不见的地方静默改变容灾行为。

## 耦合关系图
```mermaid
flowchart LR
    B([本子模块])
    L[llm容灾适配]
    A[模型适配 adapters]
    K[知识采集/检索]
    S[技能与 MCP]
    O[openai / httpx / pydantic / langchain]
    B -- 共享错误码字符串 --> L
    B -- 共享错误码字符串 --> K
    A -- 异常上抛 --> B
    B -- FailureContext --> L
    O -- 异常类型即契约 --> B
    K -- 复用 sanitize 串接协议 --> B
    B -- 实例级配置默认值 --> S
```

## 耦合的特性
- **对象**：[[repos/infra/submodules/llm容灾适配/overview]]
  **耦合点**：`error_code` 点分码的**字符串字面量**。容灾层按 `model.rate_limited`/`model.unavailable`/`output.truncated`/`output.format_error` 前缀做策略分支，本子模块用 `metadata["is_rate_limit"]`、`metadata["status_code"]`、`metadata["finish_reason"]` 富化同一语义——码与元数据是**双写冗余**，只改其一就会让下游走错分支。
- **对象**：模型适配层（adapters）
  **耦合点**：抛异常的一方与映射的一方必须就「异常链结构」达成一致。映射器依赖 `__cause__`/`__context__` 单向链回溯，适配层若 `raise X from None` 会切断链，导致原始 `raw_output`/`status_code` 丢失。
- **对象**：知识采集与检索链
  **耦合点**：`KnowledgePipelineError(stage=...)` 的 `stage` 字符串直接拼进码位（`knowledge.{stage}_error`），`stage` 成为隐式枚举契约；同时 `FailureContext.failed_stage` 与 `metadata["pipeline_stage"]` 两处存放阶段信息。
- **对象**：技能与 MCP 扩展
  **耦合点**：仅通过 `infra/__init__.py` 的 `__all__` 名字面耦合；`SkillAccessDeniedError` 是唯一语义出口，扩展层不应自行构造 `PermissionError`——虽然后者也被默认规格表兜底。
- **对象**：Protobuf 式「协议自省」契约（`ClassifiableErrorProtocol`）（低置信度）
  **耦合点**：映射器对**任何** `isinstance(curr, ClassifiableErrorProtocol)` 的异常直接直通其 `error_code`/`user_friendly_hint`/`to_failure_metadata()`，即"自带分类的异常优先于配置表"。这形成一条**隐式优先级协议**：业务方新增自描述异常即可绕过 `DEFAULT_EXCEPTION_SPECS`，无需改本子模块。

## 耦合方式
1. **共享错误码/键名（字符串级）**——双向、最脆弱：既是 `error_code` 取值域，也是 `metadata` 键名（`status_code`/`is_rate_limit`/`finish_reason`/`schema_name`/`pipeline_stage`/`exception_class`/`user_friendly_hint`/`http_status_code`）。映射器对 `http_status_code`/`status_code`/`is_rate_limit`/`finish_reason` 使用 `setdefault`，即**静态 Spec 元数据优先、鸭子类型补充其次、`extra_metadata` 最后覆盖**。
2. **直接调用（单向）**——适配层/采集层 → 本子模块；本子模块不回调任何业务特性，`semantic_scorer`/`text_extractor`/`routing_key_resolver` 均由调用方注入（控制反转）。
3. **协议级耦合**——openai/httpx/pydantic/langchain 的异常**类型即接口**：`DEFAULT_EXCEPTION_SPECS` 以 `isinstance` 元组硬绑定第三方类，SDK 大版本升级改名即整条规格失效（静默退化为 `system.unknown_error`）。
4. **配置级耦合**——`RegistryExceptionMapper(max_error_length=1000, enable_sanitization=True)`、`TwoStageQualityEvaluator(min_valid_length=15)`、`_SENSITIVE_PATTERN`（`sk-` + 16 位以上、`Bearer ...`）为构造期/模块期常量；调用方若自行改写实例参数，同一进程内会出现两种脱敏强度。
5. **管道顺序耦合（时序）**——`InputSanitizationPipeline` 的 `RunnableLambda` 顺序固定为「控制字符 → Windows 路径 → trim → extra_steps」：先删控制字符再规范化路径，反过来会遗留 `\x00` 阻断路径正则；`extra_steps` 只能追加在链尾，无法插入中间。
6. **字节与字符串双层耦合**——`LenientJsonPayloadRepairer` 在**未解码字节**上工作（先 `json.loads` 试探，失败才转义），`InputSanitizationPipeline` 在**已解码字符串**上工作；两者组合顺序颠倒会双重转义（`\\` 变 `\\\\`）。

## 解耦边界与注意
- **牵连点：改任意 `error_code`** → 容灾策略分支、前端 hint 映射、告警聚合规则、历史日志检索词全部失效。
  **同步检查**：全仓 grep 该码字面量；确认 `default_exception_specs.py` 与 `exceptions.py` 中的同名码（`model.unavailable`、`output.format_error`）两处语义仍一致。
- **牵连点：改 `message_template` 或 `_format_pydantic_error`** → 消息进入 `error_message` 并可能命中 `_SENSITIVE_PATTERN`；模板里若出现用户数据，脱敏是唯一防线。
  **同步检查**：确认未超出 `max_error_length`，否则尾部落 `... [log_truncated]`，把关键字段切掉。
- **牵连点：改净化正则**（`_CTRL_CHARS_RE`/`_WIN_PATH_RE`/`_INVALID_JSON_ESCAPE_RE`）→ 同时影响 LLM 输入清洗与网关字节修复两条路径。
  **同步检查**：`_WIN_PATH_RE` 用 `[^\s"\'<>|?*]+` 匹配，改动后必须回归「URL 中的 `//`、相对路径 `./`、含空格路径」；`_INVALID_JSON_ESCAPE_RE` 用了负向后视，需确认 Python 版本支持等宽后视。
  **漏改后果**：静默产出非法 JSON，网关报 400 而非本地报错，排查成本极高。
- **牵连点：改 `min_valid_length` 或评分钳制** → 直接改变「条目是否进入知识库」的录取率，且 L1 命中时**不消耗 Token**、L2 才调用 `semantic_scorer`；阈值下调会放大 LLM 调用量。
  **注意**：`_clamp_score` 会把 `NaN` 之外的一切强行压进 `[0,1]`，语义评分返回异常值不会报错，只会被静默截断为 0 或 1。
- **牵连点：新增自描述异常（实现 `ClassifiableErrorProtocol`）** → 优先级高于全部注册规则，可能**遮蔽**原本由 `DEFAULT_EXCEPTION_SPECS` 精确处理的场景（例如自描述异常吞掉 `429` 的 `is_rate_limit` 元数据）。
  **同步检查**：确认新异常的 `metadata` 已带 `status_code`/`is_rate_limit`。
- **牵连点：`infra/__init__.py` 的 `__all__`** → 这是仓外唯一名字面；增删名字即变更对外 API。注意 `__init__` 顶部执行 `os.environ.setdefault("PYTHONUTF8", "1")`，属进程级副作用，导入顺序会影响其他模块的编码行为（低置信度）。
- **同步检查清单**：改 `FailureContext` 字段 → 本子模块 `__call__` 组装处 + 容灾层消费处；改元数据键名 → `_build_metadata` + Spec 的 `static_metadata` + 下游读取点，三处必须同改。

## 相关页面
- [[repos/infra/overview]]（仓级定位）
- [[repos/infra/architecture]]（分层与契约归属）
- [[repos/infra/submodules/异常映射与净化质量/overview]]
- [[repos/infra/submodules/异常映射与净化质量/api-both]]
- [[repos/infra/submodules/异常映射与净化质量/constrains]]
- [[repos/infra/submodules/异常映射与净化质量/data-models]]
- [[repos/infra/submodules/llm容灾适配/overview]]
