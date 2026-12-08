---
title: 异常映射与净化质量 设计约束与规格
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - infra/exceptions.py
  - infra/default_exception_specs.py
  - infra/registry_exception_mapper.py
  - infra/sanitization_pipeline.py
  - infra/quality_evaluator.py
  - infra/__init__.py
confidence: high
status: active
---

# 异常映射与净化质量 设计约束与规格
> 最不可违反的底线：**任何失败路径都必须收敛为一个带点分错误码的 `FailureContext`，且其 `error_message` 不得包含原始密钥**；异常实例在映射过程中必须保持**零副作用不可变**。覆盖异常分类、文本/字节净化、质量评分三类业务的全部可验证约束。

## 设计原则与约束缘由
- **开闭原则落地为声明式 Spec**：新增第三方异常只加一条 `ExceptionMappingSpec`，不改映射器代码；`register_rule` 保留给极端定制（来源：`code:infra/registry_exception_mapper.py:register_spec()`）。
- **不篡改异常实例**：早期实现可能对原始异常 `setattr` 注入分类结果，现以内部 `_MatchResult` 载体替代，避免污染调用方仍在使用的异常对象、也避免同一异常被二次映射时读到脏数据（来源：`code:infra/registry_exception_mapper.py:_MatchResult`，低置信度）。
- **协议自省优先于配置表**：业务异常自带 `error_code` 时配置表不应覆盖，保证「就近定义语义」不被全局表劫持（来源：`code:infra/registry_exception_mapper.py:_match_exception()`）。
- **净化只做无损可逆变换**：控制字符剔除、反斜杠转正斜杠、首尾空白裁剪，均为可解释变换，不做语义改写，避免破坏原文可比性（来源：`code:infra/sanitization_pipeline.py:_normalize_windows_paths()`，低置信度）。
- **质量评估先省钱再花钱**：L1 长度拦截与路由规则零 Token，只有 L1 不裁决时才调用 L2 语义评分（来源：`code:infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate()`）。

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 5 |
| 功能特性约束 | [[#2. 功能特性约束]] | 6 |
| 业务规则约束 | [[#3. 业务规则约束]] | 8 |
| 规格约束 | [[#4. 规格约束]] | 7 |
| 硬件约束 | [[#5. 硬件约束]] | 0 |
| 安全约束 | [[#6. 安全约束]] | 4 |
| 版本限定约束 | [[#7. 版本限定约束]] | 2 |

## 1. 业务场景约束
| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅覆盖 openai/httpx/pydantic/langchain/asyncio 五类库的已知异常 | 未列入的第三方异常退化为 `system.unknown_error`，但仍保证不抛二次异常 | code:infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | [[repos/infra/submodules/异常映射与净化质量/api-both]] |
| 场景支持 | 限流（429）/超时/上游不可用必须可区分 | 分别映射为 `model.rate_limited`、`model.unavailable`(+504)、`model.unavailable`(+503) | code:infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | [[repos/infra/submodules/llm容灾适配/overview]] |
| 场景支持 | 输出截断必须可与格式错误区分 | `LengthFinishReasonError`→`output.truncated` 并回填 `finish_reason="length"` 与 `raw_output`；解析失败→`output.format_error` | code:infra/default_exception_specs.py:_extract_length_error_meta() | — |
| 可配置参数 | 三条构造期参数决定行为 | `default_category`、`max_error_length`、`enable_sanitization`；`enable_sanitization=False` 时脱敏完全关闭 | code:infra/registry_exception_mapper.py:RegistryExceptionMapper.__init__() | [[#6. 安全约束]] |
| 接口规格 | 主入口全 keyword-only | `__call__(exc, *, trace_id, failed_stage, ...)`，禁止位置传参，防止 trace_id/stage 错位 | code:infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__() | — |

## 2. 功能特性约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 初始化恢复 | Spec 注册顺序即匹配优先级 | `register_specs` 顺序遍历，首条命中即返回；`DEFAULT_EXCEPTION_SPECS` 已按「限流→超时→不可用→截断→校验→解析→400→越权」排列 | 顺序颠倒导致宽泛异常抢先命中，错误码全归一类 | code:infra/registry_exception_mapper.py:register_specs() | — |
| 设计原则 | 禁止对原始异常做属性注入 | 匹配结果只放内部 `_MatchResult` | 调用方异常被污染，二次映射结果漂移 | code:infra/registry_exception_mapper.py:ExceptionMappingSpec | — |
| 兼容性 | 点分错误码是外部契约 | `model.*`/`output.*`/`intent.*`/`knowledge.*`/`integration.*` 前缀语义稳定，不得随意改名 | 容灾层分支失效，退化为默认策略 | code:infra/default_exception_specs.py | [[repos/infra/submodules/llm容灾适配/overview]] |
| 特性开关 | 净化步骤可追加但不可插队 | `extra_steps` 只能 `chain \| RunnableLambda(step)` 追加在链尾 | 插入中间需重写 `__init__`，否则顺序假设被破坏 | code:infra/sanitization_pipeline.py:InputSanitizationPipeline.__init__() | — |
| 场景级联 | 匹配命中后必须完成脱敏+截断才出参 | `_sanitize_and_truncate` 在组装前无条件执行（除非禁用） | 密钥/超长文本外泄或撑爆日志 | code:infra/registry_exception_mapper.py:_sanitize_and_truncate() | [[#6. 安全约束]] |
| 回退策略 | 无匹配时降级而非抛出 | 无 `_MatchResult` 时用 `default_category` + `[{类名}] {exc}` 兜底 | 映射器自身抛异常，原始错误被埋没 | code:infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__() | — |

## 3. 业务规则约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 协议自省优先级最高 | `ClassifiableErrorProtocol` 实例直通，跳过全部规则 | 自描述异常被配置表覆盖，语义丢失 | code:infra/registry_exception_mapper.py:_match_exception() | — |
| 业务逻辑 | 异常链回溯须防环 | `_iter_exception_chain` 用 `id()` 去重，沿 `__cause__ or __context__` 单向遍历 | 自引用异常链死循环 | code:infra/registry_exception_mapper.py:_iter_exception_chain() | — |
| 业务逻辑 | 元数据优先级固定 | Spec 静态元数据 → 异常链鸭子类型（`setdefault`）→ `extra_metadata` 覆盖 | 优先级写反则外部注入的 status_code 被覆盖/反之失效 | code:infra/registry_exception_mapper.py:_build_metadata() | — |
| 业务逻辑 | `raw_output` 单独晋升顶层字段 | 提取器返回的 `raw_output` 从 metadata 中 `pop` 出来，提到 `FailureContext.raw_output` | 同一数据两处存放，下游读到不一致 | code:infra/registry_exception_mapper.py:register_spec() | [[repos/infra/submodules/异常映射与净化质量/data-models]] |
| 可靠性 | 字节修复必须"能解不修" | 先 `json.loads` 试探成功即原样返回，失败才转义 | 无条件转义会把合法 `\\` 二次转义，破坏 JSON | code:infra/sanitization_pipeline.py:repair_raw_json_bytes() | — |
| 可靠性 | 空输入短路 | `sanitize("")`/`sanitize(None)`→`""`；`repair_raw_json_bytes(b"")` 原样返回 | 空值进入 Runnable 链产生 None 传播 | code:infra/sanitization_pipeline.py:InputSanitizationPipeline.sanitize() | — |
| 并发 | 映射器/评估器非线程安全 | `_rules: list`、`_rules: dict` 为实例级可变结构，无锁；应构造期一次性注册后只读共享 | 运行期并发注册导致规则漏注册或顺序错乱 | code:infra/quality_evaluator.py:register_rule() | — |
| 取舍缺陷 | 语义评分异常值被静默钳制 | `_clamp_score` 把任意值压入 `[0,1]`，不报错 | 评分器 bug 被掩盖，表现为"质量恒 0/恒 1" | code:infra/quality_evaluator.py:_clamp_score() | — |

## 4. 规格约束
| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | `max_error_length` | 1000 字符 | 运行时可配（构造参数） | 截断并追加 `... [log_truncated]` | code:infra/registry_exception_mapper.py:_sanitize_and_truncate() | — | — |
| 规格档位 | `DEFAULT_EXCEPTION_SPECS` 条目数 | 9 条 | 编译期固定（元组常量） | 新增需改文件并重新注册 | code:infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | — | — |
| 容量 | `min_valid_length` | 15 字符 | 运行时可配 | 低于阈值直接返回 `0.0`，不进 L2 | code:infra/quality_evaluator.py:TwoStageQualityEvaluator.__init__() | — | — |
| 性能 | 评分区间 | `[0.0, 1.0]` | 编译期固定 | 越界钳制 | code:infra/quality_evaluator.py:_clamp_score() | — | — |
| 容量 | 密钥识别最小长度 | `sk-` + ≥16 位 | 编译期固定（正则） | 未命中则不脱敏 | code:infra/registry_exception_mapper.py:_SENSITIVE_PATTERN | 更短的伪 key 无法识别 | [[#6. 安全约束]] |
| 容量 | 控制字符剔除区间 | `\x00-\x08 \x0b \x0c \x0e-\x1f` + `\u200b-\u200d` + `\ufeff` | 编译期固定 | 直接删除（非替换） | code:infra/sanitization_pipeline.py:_CTRL_CHARS_RE | 保留 `\t`(0x09)/`\n`(0x0a)/`\r`(0x0d) | — |
| 性能 | 净化链固定 3 段 + N 段追加 | 3~3+N | 构造期固定 | — | code:infra/sanitization_pipeline.py:InputSanitizationPipeline.__init__() | 每段一次全量正则扫描，N 段即 N 次遍历 | — |

## 5. 硬件约束
| 类别 | 约束 | 描述 | 来源 | 影响 | 关联 |
|---|---|---|---|---|---|
（本子模块为纯软件层，无硬件相关约束。）

## 6. 安全约束
| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 密钥必须脱敏 | `sk-`+16 位以上、`Bearer <token>` 由 `_SENSITIVE_PATTERN` 替换为 `[REDACTED]` | code:infra/registry_exception_mapper.py:_SENSITIVE_PATTERN | API Key 落入日志/`FailureContext` 并随观测链外传 | [[repos/infra/architecture]] |
| 脱敏不可默认关闭 | `enable_sanitization` 默认 `True`；关闭需显式传参并承担审计责任 | code:infra/registry_exception_mapper.py:RegistryExceptionMapper.__init__() | 生产环境静默泄露凭据 | — |
| 工作区越权必须拦截 | `PermissionError` 映射为 `integration.path_access_denied`，提示"操作路径超出授权工作区范围" | code:infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | 越权被误报为系统错误，掩盖安全事件 | — |
| 技能越权必须专用码 | 仅可由 `SkillAccessDeniedError` 表达，含 `agent_name`/`skill_name` | code:infra/exceptions.py:SkillAccessDeniedError.__init__() | 审计无法定位越权主体 | — |

## 7. 版本限定约束
| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| 无重试语义 | 映射器只分类，不含退避/重试 | 由 [[repos/infra/submodules/llm容灾适配/overview]] 承担 | code:infra/registry_exception_mapper.py | — |
| 正则脱敏覆盖面有限 | 仅覆盖 OpenAI 风格 key 与 Bearer token，不识别其他云厂商凭据格式 | 可扩展 `_SENSITIVE_PATTERN` 或在 Spec 层自定义脱敏 | code:infra/registry_exception_mapper.py:_SENSITIVE_PATTERN | [[#6. 安全约束]] |

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 新增 `ExceptionMappingSpec` | 注册顺序、`error_code` 唯一性、是否遮蔽既有更精确规则 | 初始化恢复 | [[#2. 功能特性约束]] |
| 修改 `error_code` 字面量 | 容灾层分支、告警聚合、历史日志检索、`exceptions.py` 同名码 | 兼容性 | [[#2. 功能特性约束]] |
| 修改 `_SENSITIVE_PATTERN` | 误杀（正常文本含 `sk-`）、漏杀、性能（回溯） | 安全约束 | [[#6. 安全约束]] |
| 修改净化正则 | 与另一条路径（字节/字符串）的同向性、JSON 合法性回归 | 可靠性 | [[#3. 业务规则约束]] |
| 修改 `_build_metadata` 键名 | Spec 的 `static_metadata`、`extra_metadata` 注入点、下游读取点三处 | 业务逻辑 | [[repos/infra/submodules/异常映射与净化质量/data-models]] |
| 新增自描述异常 | 是否遮蔽配置表精确规则、metadata 是否含 `status_code`/`is_rate_limit` | 业务逻辑 | [[#3. 业务规则约束]] |
| 调整 `min_valid_length` | L2 语义评分调用量、入库录取率 | 容量 | [[#4. 规格约束]] |

## 取值变更影响
| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `max_error_length` 调小 | 构造映射器 | 关键诊断字段被截断，`... [log_truncated]` 后信息全失 | [[#4. 规格约束]] |
| `enable_sanitization=False` | 构造映射器 | 全部 `FailureContext.error_message` 含明文凭据 | [[#6. 安全约束]] |
| `min_valid_length` 调大 | 构造评估器 | L1 直接判 0，更多条目被丢弃且不消耗 Token | [[#4. 规格约束]] |
| `extra_steps` 变更 | 构造净化管道 | 所有经 `sanitize` 的 LLM 输入同步变化 | [[#2. 功能特性约束]] |

## 约束影响的页面
- [[repos/infra/submodules/异常映射与净化质量/overview]]
- [[repos/infra/submodules/异常映射与净化质量/api-both]]
- [[repos/infra/submodules/异常映射与净化质量/feature-coupling]]
- [[repos/infra/submodules/异常映射与净化质量/data-models]]
- [[repos/infra/submodules/llm容灾适配/overview]]
- [[repos/infra/architecture]]
- [[repos/infra/overview]]

---

## 附录A: 决策追溯
| 决策点 | 选择方案 | 否决方案 | 否决原因 | 选择理由 | 来源 |
|---|---|---|---|---|---|
| 映射规则的表达方式 | 冻结 dataclass `ExceptionMappingSpec` + 闭包规则 | 长 `if/elif isinstance` 链 | 违反开闭原则，新增异常必须改映射器 | 声明式可批量注册、可测试、纯标准库无框架依赖 | code:infra/registry_exception_mapper.py |
| 匹配结果载体 | 内部 `_MatchResult` | 对原始异常 `setattr` 注入分类 | 污染调用方异常，二次映射漂移 | 零副作用、异常实例全程不可变 | code:infra/registry_exception_mapper.py |
| 质量规则的注册方式 | 实例级 `self._rules: dict` | `ClassVar` + `__init_subclass__` 类级魔法 | 全局共享导致实例间串味、继承难以追踪 | 实例隔离、链式注册、易测试 | code:infra/quality_evaluator.py |
| 文本净化实现 | LangChain `RunnableLambda` 管道 | 手写顺序函数调用 | 无法直接复用同步/异步双模执行 | 一套链同时获得 `invoke`/`ainvoke` | code:infra/sanitization_pipeline.py |
| 字节 JSON 修复策略 | 先试解、失败才转义单反斜杠 | 无条件转义全部反斜杠 | 合法 `\\` 被二次转义 | 最小侵入，合法请求零改动 | code:infra/sanitization_pipeline.py |
