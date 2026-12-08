---
title: 可观测性与质量治理
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/observability/legacy_context.py:log_execution()
  - sources/infra/observability/legacy_context.py:bind_observability_context()
  - sources/infra/observability/legacy_context.py:get_current_trace_id()
  - sources/infra/observability/core.py:EvaluationObservabilityDecorator()
  - sources/infra/observability/core.py:MetricRegistry()
  - sources/infra/observability/core.py:SinkRegistry()
  - sources/infra/sanitization_pipeline.py:InputSanitizationPipeline.asanitize()
  - sources/infra/sanitization_pipeline.py:repair_raw_json_bytes()
  - sources/infra/quality_evaluator.py:TwoStageQualityEvaluator.evaluate()
confidence: high
status: active
---

# 接口：可观测性与质量治理
> 对外暴露「上下文绑定 + 日志装饰器 + 评估观测装饰器 + 输入清洗 + 两级质量评分」五类入口，全部为进程内 Python 调用，无网络/消息接口。

## 对外接口
| 接口 | 签名/协议 | 职责 | 入参 | 出参 | 关联契约 |
|---|---|---|---|---|---|
| `log_execution` | `(operation_name: str \| None = None, level: int = INFO) -> decorator` | 记录函数 start/succeed/fail 与耗时，异常原样抛出 | 事件名/日志级别 | 装饰后的 sync 或 async 函数 | — |
| `bind_observability_context` | `(trace_id=None, session_id=None, is_verbose=None, stream_queue=None) -> tuple[Token]` | 请求入口绑定 trace/session/verbose/流式队列 | 四者可空，trace_id 空则生成 `tr_<uuid12>` | 4 个 ContextVar Token，须回传 reset | — |
| `reset_observability_context` | `(tokens: tuple) -> None` | 请求结束无损重置全部上下文 | `bind_*` 返回的 token 元组 | None | — |
| `get_current_trace_id` / `get_current_session_id` | `() -> str` | 读取当前协程上下文标识 | — | 默认 `tr_none` / `sess_none` | — |
| `emit_component_status` | `(message: str, *, phase: str = "running") -> None` | 向当前流式队列非阻塞推送组件状态 | 消息、阶段 | None（队列为空则静默） | — |
| `setup_global_observability_logging` | `(log_level="info", enable_verbose=False, log_dir=..., backup_days=14)` | 初始化 root logger、脱敏过滤器与三路文件 handler | 级别/verbose/目录/保留天数 | None，幂等（按 handler 标记去重） | — |
| `ContextAndSanitizeFilter` | `logging.Filter` | 注入 trace_id/session_id 并脱敏 Bearer、`sk-*`、内网 IP、raw_payload | LogRecord | bool | — |
| `SessionRoutingFileHandler` | `logging.Handler` | 按 session_id 分流写入 `sessions/<sid>.log`，LRU 限 64 句柄 | session 目录 | None | — |
| `EvaluationObservabilityDecorator` | `(inner, *, domain="default", enabled_metrics=None, calculators=None, sink=None, sink_name="html_chart", scope_key=None, ...)`，方法 `async evaluate(item)` / `export_visualization(path)` | 透明包裹评估器，采集指标并写 sink，采集异常静默 | 被包裹评估器 + 指标名/后端配置 | 原评估分数（float），不改变语义 | 实现 `QualityEvaluatorProtocol`、`VisualizableProtocol` |
| `MetricRegistry` / `SinkRegistry` | `register(name)` / `discover(pkg)` / `create(name, **kw)` / `create_many` / `create_scoped(scope_key=)` / `get_shared(key)` | 自动扫描 `infra.observability.metrics|sinks` 包注册与实例化，按构造签名裁剪 kwargs | 插件名与参数 | 插件实例（sink 可按 scope_key 共享） | — |
| `InputSanitizationPipeline.sanitize` / `asanitize` | `(text: str) -> str`（同步/异步） | 依次去控制字符、Windows 路径反斜杠转 `/`、trim，再串接 `extra_steps` | 原文本，空串直通 | 清洗后文本 | 实现 `InputSanitizerProtocol` |
| `repair_raw_json_bytes` / `LenientJsonPayloadRepairer.repair_bytes` | `(raw_body: bytes) -> bytes` | 标准 JSON 解析失败时才转义非法单反斜杠（如 `C:\Users`） | 原始字节 | 修复后字节 | 实现 `RawPayloadRepairerProtocol` |
| `TwoStageQualityEvaluator.evaluate` | `async (item: ItemT) -> float`，构造 `(semantic_scorer, *, min_valid_length=15, routing_key_resolver=None, default_heuristic=None, heuristic_rules=None)`；`register_rule(key, fn)` 链式注册 | L1 长度拦截 + 路由快筛，未命中走 L2 语义评分，结果钳制到 `[0,1]` | 待评对象 | 0.0~1.0 分值 | 实现 `QualityEvaluatorProtocol` |

## 调用方
- 输入清洗：Guard 中间件在 `abefore_agent` 阶段调用 `InputSanitizationPipeline.asanitize` 清洗末条 `HumanMessage`，见 [[repos/infra/flows/Worker装配与执行链/主干流程]]。
- 质量评估与观测装饰器：Worker/评估装配处包裹业务评估器，见 [[repos/infra/flows/Worker装配与执行链/主干流程]]。
- trace/log 上下文：全仓组件经 `get_current_trace_id()` 读取，不直接依赖 handler 实现，见 [[repos/infra/submodules/可观测性与质量治理/feature-coupling]]。
- 上下文边界与线程/协程约束见 [[repos/infra/submodules/可观测性与质量治理/constrains]]。
