---
title: 异常体系与映射
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/exceptions.py
  - sources/infra/default_exception_specs.py
  - sources/infra/registry_exception_mapper.py
  - sources/infra/deepagent/middlewares/bridge.py
confidence: high
status: active
---

# infra 设计约束与规格（异常体系与映射）
> 最不可违反的底线：**图中断（GraphInterrupt/Interrupt）绝不可被异常映射吞掉；异常码是跨模块隐式契约，只能新增不能改动既有语义**。覆盖范围：业务异常基类族、声明式映射规格表、映射器、DeepAgent 运行时边界。

## 设计原则与约束缘由

坚持「业务异常自描述、第三方异常声明式映射、映射器零副作用」三层分离：业务层只抛 `AgentBusinessError` 子类并自带点分码，基础设施层用 `ExceptionMappingSpec` 数据表把 SDK 异常翻译成同一语言，映射器只在外部构造 `_MatchResult` 而非 `setattr` 篡改原异常实例，从而保证异常对象可安全跨协程/跨任务复用。（设计原则：低置信度，依据代码注释「零副作用，不修改异常实例」推断）

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 2 |
| 功能特性约束 | [[#2. 功能特性约束]] | 3 |
| 业务规则约束 | [[#3. 业务规则约束]] | 5 |
| 规格约束 | [[#4. 规格约束]] | 3 |
| 硬件约束 | [[#5. 硬件约束]] | 0 |
| 安全约束 | [[#6. 安全约束]] | 2 |
| 版本限定约束 | [[#7. 版本限定约束]] | 1 |

## 1. 业务场景约束
| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅 `AgentBusinessError` 子类可自带业务语义码 | 6 个子类各自闭集错误码，禁止在子类外硬编码字符串码 | code:sources/infra/exceptions.py:LowConfidenceIntentError() | [[repos/infra/submodules/异常体系与映射/api-both]] |
| 接口规格 | 调用映射器必须显式给出 `trace_id` 与 `failed_stage` | 二者为关键字必填参数，缺失即 TypeError | code:sources/infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__() | [[repos/infra/flows/异常映射与失败上下文/主干流程]] |

## 2. 功能特性约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 规格表顺序即匹配优先级 | `DEFAULT_EXCEPTION_SPECS` 按「限流/超时/连接 → 输出校验 → 网关参数」分组声明 | 顺序颠倒使重叠类型归类错误 | code:sources/infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| 回调检查 | 自描述协议优先级高于全部注册规则 | `_match_exception` 先判 `ClassifiableErrorProtocol` 再遍历 `_rules` | 协议异常被错误规格覆盖，语义丢失 | code:sources/infra/registry_exception_mapper.py:_match_exception() | [[repos/infra/submodules/异常体系与映射/feature-coupling]] |
| 回退策略 | `exception_mapper` 为 None 时原样抛出 | `_raise_mapped_if_configured` 短路返回，不构造 FailureContext | 上层收到原始异常，无法按 category 分支 | code:sources/infra/deepagent/middlewares/bridge.py:_raise_mapped_if_configured() | [[repos/infra/submodules/异常体系与映射/api-both]] |

## 3. 业务规则约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | `GraphInterrupt`/`Interrupt` 按类名直接 re-raise | 不 import 具体类型而比对 `type(exc).__name__`，避免版本耦合 | 图中断被吞，工作流挂死 | code:sources/infra/deepagent/middlewares/bridge.py:awrap_model_call() | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| 业务逻辑 | `map_deepagent_exception` 必须幂等 | 入参已是 `DeepAgentExecutionError` 时原实例返回 | 重复包装导致 error_code 被覆写、hint 丢失 | code:sources/infra/deepagent/middlewares/bridge.py:map_deepagent_exception() | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| 业务逻辑 | 工具边界 `UnicodeError` 转 ToolMessage 不抛出 | 收敛为 `[TOOL_ERROR]` 文案并回灌 `tool_call_id`/`name` | 编码异常中断整个 Agent 轮次 | code:sources/infra/deepagent/middlewares/bridge.py:awrap_tool_call() | [[repos/infra/submodules/异常体系与映射/feature-coupling]] |
| 并发 | 异常链遍历必须按 `id()` 去重 | `_iter_exception_chain` 用 `visited` 集合沿 `__cause__`/`__context__` 迭代 | `__context__` 成环时死循环 | code:sources/infra/registry_exception_mapper.py:_iter_exception_chain() | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| 取舍缺陷 | 仅覆盖两类凭证形态的脱敏 | 正则只匹配 `sk-xxx` 与 `Bearer xxx` | 其他凭证（DB 串、私钥）明文进日志 | code:sources/infra/registry_exception_mapper.py:_SENSITIVE_PATTERN | [[repos/infra/submodules/异常体系与映射/data-models]] |

### 迁移规则矩阵
| 迁移方向 | 条件 | 动作 | 约束 | 来源 | 关联 |
|---|---|---|---|---|---|
| 原始异常 → FailureContext | 命中规格或自描述 | 脱敏+截断后构造 | 必须先脱敏后落 metadata | code:sources/infra/registry_exception_mapper.py:_sanitize_and_truncate() | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| FailureContext → DeepAgentExecutionError | 经中间件映射 | `raise mapped from exc` | 保留原始异常为 `__cause__` | code:sources/infra/deepagent/middlewares/bridge.py:DeepAgentExecutionError() | [[repos/infra/submodules/异常体系与映射/state-transition]] |

## 4. 规格约束
| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | `max_error_length` | 1000 字符 | 运行时构造可配 | 截断并追加 `... [log_truncated]` | code:sources/infra/registry_exception_mapper.py:RegistryExceptionMapper() | — | [[repos/infra/submodules/异常体系与映射/data-models]] |
| 容量 | 内置规格条目数 | 8 条（限流/超时/连接/截断/校验/解析/参数/权限） | 运行时可注册扩展 | — | code:sources/infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | — | [[repos/infra/submodules/异常体系与映射/feature-coupling]] |
| 档位 | `default_category` | `system.unknown_error` | 运行时构造可配 | 兜底不丢弃异常 | code:sources/infra/registry_exception_mapper.py:RegistryExceptionMapper() | — | [[repos/infra/submodules/异常体系与映射/api-both]] |

## 5. 硬件约束
| 类别 | 约束 | 描述 | 来源 | 影响 | 关联 |
|---|---|---|---|---|---|
| — | 无硬件相关约束 | 纯软件层模块 | — | — | — |

## 6. 安全约束
| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 错误文案必须脱敏 | `enable_sanitization=True` 时正则替换为 `[REDACTED]`，关闭即合规风险 | code:sources/infra/registry_exception_mapper.py:_sanitize_and_truncate() | 密钥泄漏进日志/用户可见文案 | [[repos/infra/submodules/异常体系与映射/feature-coupling]] |
| 路径越权必须拦截为固定码 | `PermissionError` 映射为 `integration.path_access_denied` | code:sources/infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS | 越权路径行为对调用方可探测 | [[repos/infra/submodules/异常体系与映射/api-both]] |

## 7. 版本限定约束
| 约束 | 当前版本限制 | 未来计划 | 来源 | 关联 |
|---|---|---|---|---|
| 协议以鸭子类型满足 | 不显式继承 `ClassifiableErrorProtocol`，依赖属性约定 | 未提及演进计划 | code:sources/infra/exceptions.py:AgentBusinessError() | [[repos/infra/submodules/异常体系与映射/overview]] |

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 新增/修改 error_code 字符串 | 恢复策略分支表、前端文案映射、日志告警规则 | 业务逻辑 | [[repos/infra/submodules/异常体系与映射/feature-coupling]] |
| 调整 `DEFAULT_EXCEPTION_SPECS` 顺序 | 重叠异常类型（TimeoutError/APIConnectionError）归类结果 | 设计原则 | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| 改动中间件异常边界 | GraphInterrupt/Interrupt 放行、UnicodeError→ToolMessage、幂等短路 | 业务逻辑 | [[repos/infra/submodules/异常体系与映射/state-transition]] |
| 升级 openai/httpx/pydantic/langchain | `exc_types` 元组是否仍覆盖新异常层级 | 兼容性 | [[repos/infra/api-depend]] |
| 修改 metadata 键名 | `_build_metadata` 的 setdefault 键、`DeepAgentExecutionError` 读取的 `user_friendly_hint` | 并发/可靠性 | [[repos/infra/submodules/异常体系与映射/data-models]] |

## 取值变更影响
| 变更项 | 触发操作 | 影响范围 | 关联 |
|---|---|---|---|
| `max_error_length` 调小 | 构造 mapper 时传参 | 长堆栈错误信息被截断，排障信息减少 | [[repos/infra/submodules/异常体系与映射/data-models]] |
| `enable_sanitization=False` | 构造 mapper 时传参 | 全链路文案与 metadata 明文，合规风险 | [[repos/infra/submodules/异常体系与映射/data-models]] |
| `default_category` 改值 | 构造 mapper 时传参 | 未匹配异常的 category，恢复策略兜底分支随之变化 | [[repos/infra/submodules/异常体系与映射/state-transition]] |

## 约束影响的页面
- [[repos/infra/submodules/异常体系与映射/overview]]
- [[repos/infra/submodules/异常体系与映射/api-both]]
- [[repos/infra/submodules/异常体系与映射/feature-coupling]]
- [[repos/infra/submodules/异常体系与映射/state-transition]]
- [[repos/infra/submodules/异常体系与映射/data-models]]
- [[repos/infra/flows/异常映射与失败上下文/主干流程]]
