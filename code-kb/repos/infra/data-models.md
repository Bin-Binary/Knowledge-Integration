---
title: infra 仓级数据模型汇总
type: data-model
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
  - sources/infra/skills/catalog_loader.py:SkillCatalog
  - sources/infra/backends/permissions.py:PathAccessRule
  - sources/infra/backends/factory.py:BackendProfile
  - sources/infra/observability/core.py:EvaluationObservation
  - sources/infra/exceptions.py:AgentBusinessError
confidence: medium
status: active
---

# infra 仓级数据模型汇总

本页是全仓数据结构的索引级视图；每个子模块的字段级细节见各自的 `data-models` 页（页尾索引）。

## 1. 核心模型一览

| 模型 | 形态 | 位置 | 关键语义 |
|---|---|---|---|
| `DeepWorkerSpec` | 配置类 | `deepagent/spec.py` | Worker 名称、模型、工具、子智能体、系统提示；全仓装配唯一输入 |
| `DeepAgentWorkerRunner` | 服务类 | `deepagent/runner.py` | 持有 spec / primary+backup model / tool_registry / skill_catalog / checkpointer / extra_tools；`_compiled_graph` 缓存 |
| `DeepAgentTelemetryMiddleware` | 中间件类 | `deepagent/middlewares/telemetry.py` | `worker_name`、`emit_telemetry`、`_round_counter` |
| `SkillCatalog` | 服务类 | `skills/catalog_loader.py` | `_skill_metadata`、`_skill_bodies`、`_global_skills`、`_agent_skills` |
| `SkillMetadata` | 值对象 | 外部 `schemas` 包 | `name`、`description`、`skill_dir`、`markdown_path`、`has_scripts` |
| `IntegrationManifest` | 清单 | 外部 `schemas` 包 | `skills.dirs` / `skills.global` / `skills.agents` |
| `PathAccessRule` | frozen dataclass | `backends/permissions.py` | `pattern`、`operations`、`mode("allow"/"deny")`、`reason` |
| `FileOperation` | Literal 枚举 | `backends/permissions.py` | `read` / `write` / `edit` / `list` / `search` |
| `BackendProfile` | Literal 枚举 | `backends/factory.py` | `ephemeral` / `wiki_restricted` / `local_sandbox` |
| `EvaluationObservation` | frozen dataclass | `observability/core.py` | `timestamp`、`domain`、`item_id`、`quality_score`、`metrics: Dict[str,float]` |
| `AgentBusinessError` | 异常基类 | `exceptions.py` | `error_code`、`raw_output`、`user_friendly_hint`、`metadata` |

## 2. 观测侧协议族（`observability/core.py`）
- `MetricCalculatorProtocol`：`name` + `compute(text, raw_item) -> Dict[str, float]`
- `ObservationSinkProtocol`：`record(obs)` + `render(output_path)`
- `VisualizableProtocol`：`export_visualization(output_path)`（按 ISP 从评估协议拆出）
- `MetricRegistry`：继承 `_BasePluginRegistry`，`_default_package = "infra.observability.metrics"`，支持 `register` / `discover` / `create` / `create_many`

## 3. 异常继承树（`exceptions.py`，均为 `AgentBusinessError` 子类）

| 子类 | error_code |
|---|---|
| `LowConfidenceIntentError` | `intent.low_confidence` |
| `StructuredOutputError` | `output.format_error` |
| `ModelServiceUnavailableError` | `model.rate_limited` / `model.unavailable` |
| `KnowledgePipelineError` | `knowledge.{stage}_error` |
| `SkillAccessDeniedError` | `integration.skill_access_denied` |

## 4. 路径治理常量
`DEFAULT_DENIED_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", ".git/*", ".git/**")`；`WIKI_THREE_STAGE_RULES` 对 `gold/*`、`gold/**`、`release/*`、`release/**` 的 `write`/`edit` 一律 deny。

## 5. 平台消息模型（外部依赖，本仓消费）
`RouteContext`（含 `safe_history`、`rag_context`、`current_input`）、`AgentResponse`、`AgentStatus`、`AgentStep` —— 均从外部 `schemas` 包导入，**非本仓定义**；本仓只负责装配与轨迹抽取。

> [!warning] 缺口（confidence: medium）
> `DeepWorkerSpec` 完整字段清单仅部分核实；`schemas` 包不在当前工作区映射内，`SkillMetadata` / `IntegrationManifest` 字段由使用点推断。补读 `deepagent/spec.py` 与 `schemas/integration.py` 后可升级为 high。

## 6. 子模块数据模型索引
- [[repos/infra/submodules/深度智能体运行时/data-models]]
- [[repos/infra/submodules/受控执行后端/data-models]]
- [[repos/infra/submodules/工具与扩展注册/data-models]]
- [[repos/infra/submodules/可观测性与质量治理/data-models]]
- [[repos/infra/submodules/异常体系与映射/data-models]]
- [[repos/infra/submodules/模型适配与容灾/data-models]]
- [[repos/infra/submodules/横切治理中间件/data-models]]
