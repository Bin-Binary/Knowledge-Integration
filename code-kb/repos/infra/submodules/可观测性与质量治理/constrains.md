---
title: 可观测性与质量治理
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/legacy_context.py
  - sources/infra/observability/core.py
  - sources/infra/sanitization_pipeline.py
  - sources/infra/quality_evaluator.py
confidence: high
status: active
---

# infra / 可观测性与质量治理 设计约束与规格
> 底线：可观测性与治理能力必须对业务透明——不改变被装饰对象的返回值语义、不因自身故障中断主流程，且不得因日志泄露密钥/内网信息。

## 设计原则与约束缘由
- **透明装饰**：`EvaluationObservabilityDecorator.evaluate` 先取内层分数，指标采集全部包在 `try/except` 内仅 `logger.warning`，保证观测失败不影响评分结果。
- **异常原样抛出**：`log_execution` 只记录耗时与错误，`raise` 不改写异常类型与栈，避免掩盖业务故障。
- **接口隔离（ISP/DIP）**：可视化能力独立为 `VisualizableProtocol`，核心装饰器仅依赖三个抽象协议，不反向依赖业务 Schema。
- **零业务耦合**：本子模块不含业务字段推断，全部输入输出通过可注入的 `text_extractor` / `id_extractor` / `semantic_scorer` 回调适配。

## 约束分类索引
| 约束类型 | 归属section | 本页条目数 |
|---|---|---|
| 业务场景约束 | [[#1. 业务场景约束]] | 2 |
| 功能特性约束 | [[#2. 功能特性约束]] | 5 |
| 业务规则约束 | [[#3. 业务规则约束]] | 6 |
| 规格约束 | [[#4. 规格约束]] | 4 |
| 安全约束 | [[#6. 安全约束]] | 3 |

## 1. 业务场景约束
| 类别 | 约束 | 描述 | 来源 | 关联 |
|---|---|---|---|---|
| 场景支持 | 仅支持异步/同步普通函数埋点 | `log_execution` 遇到 async generator 函数直接原样返回，不包装 | code:sources/infra/observability/legacy_context.py:log_execution() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 接口规格 | `evaluate` 必须为协程 | `QualityEvaluatorProtocol` 约定异步；同步实现无法参与装饰器链 | code:sources/infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |

## 2. 功能特性约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 设计原则 | 观测装饰器不得改变返回值 | 返回内层 `score` 原值，仅 `round(score,4)` 用于观测快照 | 上游阈值判定漂移 | code:sources/infra/observability/core.py:EvaluationObservabilityDecorator.evaluate() | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |
| 初始化恢复 | 日志初始化必须幂等 | 以 `_is_agent_file_handler` 标记与 StreamHandler 存在性检查去重，重复调用不叠加 handler | 日志重复输出、句柄泄漏 | code:sources/infra/observability/legacy_context.py:setup_global_observability_logging() | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |
| 兼容性 | 公共 API 由 `__all__` 显式声明 | legacy 侧导出名与 core 侧七类符号去重合并，变动即破坏全仓 `from infra.observability import *` | 上游导入报错 | code:sources/infra/observability/__init__.py | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 特性开关 | 指标与后端均按名启用 | `enabled_metrics` 为空即装载全部注册指标；`sink_name` 默认 `html_chart` | 未注册名抛 `LookupError` | code:sources/infra/observability/core.py:MetricRegistry.create_many() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 回退策略 | 清洗链支持追加步骤但不支持替换内置顺序 | 内置三步固定在前，`extra_steps` 仅追加尾部 | 自定义清洗无法前置，需自带归一逻辑 | code:sources/infra/sanitization_pipeline.py:InputSanitizationPipeline.__init__() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |

## 3. 业务规则约束
| 类别 | 约束 | 描述 | 违反后果 | 来源 | 关联 |
|---|---|---|---|---|---|
| 业务逻辑 | 空文本直通不报错 | `sanitize/asanitize` 对空串返回 `""`，不进链 | 上游空判逻辑失效 | code:sources/infra/sanitization_pipeline.py:InputSanitizationPipeline.sanitize() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 业务逻辑 | L1 长度不足直接 0 分 | `len(text.strip()) < min_valid_length` 返回 `0.0`，不进入语义评分 | 浪费 Token 或误判 | code:sources/infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 业务逻辑 | 分值必须钳制到 [0,1] | `_clamp_score` 对所有出口生效 | 阈值比较越界 | code:sources/infra/quality_evaluator.py:TwoStageQualityEvaluator._clamp_score() | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 并发 | 上下文必须成对绑定/重置 | `bind_observability_context` 返回 4 个 Token，请求结束须 `reset_observability_context` | 协程间 trace 串味、verbose 泄漏 | code:sources/infra/observability/legacy_context.py:reset_observability_context() | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |
| 资源内存 | 会话日志句柄数上限 64 | 超出按 LRU 先关最旧句柄 | 文件句柄耗尽 | code:sources/infra/observability/legacy_context.py:SessionRoutingFileHandler.emit() | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |
| 取舍缺陷 | 共享 sink 依赖实例自身并发安全 | `_shared_instances` 为类级字典，无锁 | 并发写观测数据可能丢失 | code:sources/infra/observability/core.py:SinkRegistry.create_scoped() | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |

## 4. 规格约束
| 类别 | 名称 | 取值 | 可配性 | 超限处理 | 来源 | 差异说明 | 关联 |
|---|---|---|---|---|---|---|---|
| 容量 | 会话日志最大打开句柄 | 64 | 运行时可配（构造参数 `max_open_files`） | 关闭最旧句柄 | code:sources/infra/observability/legacy_context.py:SessionRoutingFileHandler.__init__() | — | — |
| 容量 | 日志文件保留天数 | 14 | 运行时可配（`backup_days`） | 逾期文件被滚动清理 | code:sources/infra/observability/legacy_context.py:setup_global_observability_logging() | — | — |
| 性能 | 日志落盘频率 | 每 midnight 滚动一次 | 编译期固定（`when="midnight"`） | — | code:sources/infra/observability/legacy_context.py:setup_global_observability_logging() | — | — |
| 性能 | 质量评估最小有效长度 | 15 字符 | 运行时可配（`min_valid_length`） | 不足返回 0.0 | code:sources/infra/quality_evaluator.py:TwoStageQualityEvaluator.__init__() | — | — |

## 6. 安全约束
| 约束 | 描述 | 来源 | 违反后果 | 关联 |
|---|---|---|---|---|
| 日志必须脱敏密钥与内网 IP | 过滤器对 `Bearer <token>`、`sk-*`、RFC1918 地址做正则替换 | code:sources/infra/observability/legacy_context.py:ContextAndSanitizeFilter.filter() | 凭据/拓扑泄露 | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |
| 非 verbose 必须丢弃原始载荷与异常栈 | `<raw_payload>` 替换为 `[REDACTED_PAYLOAD]`，并清空 `exc_info`/`exc_text` | code:sources/infra/observability/legacy_context.py:ContextAndSanitizeFilter.filter() | 用户数据落盘、排障信息缺失（有意取舍） | [[repos/infra/submodules/可观测性与质量治理/constrains]] |
| session 目录名必须净化 | session_id 中非 `[a-zA-Z0-9_-]` 字符替换为 `_`，并跳过 `sess_none/unknown/gateway` | code:sources/infra/observability/legacy_context.py:SessionRoutingFileHandler.emit() | 路径穿越 | [[repos/infra/submodules/可观测性与质量治理/data-models]] |

## 变更检查单
| 触发条件 | 必须检查 | 涉及类别 | 关联 |
|---|---|---|---|
| 修改日志格式串 | 过滤器是否先注入 `trace_id`/`session_id`，否则格式化抛错 | 功能特性 | [[repos/infra/submodules/可观测性与质量治理/feature-coupling]] |
| 新增指标/后端插件 | 包名与 `_default_package` 一致、类名不以 `_` 开头、构造签名含所需 kwargs | 功能特性 | [[repos/infra/submodules/可观测性与质量治理/api-both]] |
| 修改清洗步骤顺序 | Guard 中间件调用点、JSON 修复是否需同步 | 业务场景 | [[repos/infra/flows/Worker装配与执行链/主干流程]] |
| 修改评估分档/阈值 | 分值钳制与 L1 短路逻辑、装饰器 round 精度 | 业务规则 | [[repos/infra/submodules/可观测性与质量治理/data-models]] |

## 约束影响的页面
- [[repos/infra/submodules/可观测性与质量治理/api-both]]
- [[repos/infra/submodules/可观测性与质量治理/feature-coupling]]
- [[repos/infra/submodules/可观测性与质量治理/data-models]]
- [[repos/infra/flows/Worker装配与执行链/主干流程]]
