---
info_id: "info_7f7f3dfb0a8e0dee"
cognizer_id: "working_memory_agent"
topic: "step_2_local_sandbox_agent"
source: "chat://runtime/sess_77s1krn3mxge9txs#step_2_local_sandbox_agent"
trace_id: "tr_tmpjwg1wmxgea6jm"
---

# sess_77s1krn3mxge9txs (step_2_local_sandbox_agent)

## 核心摘要

> [!abstract] 一句话摘要
> [step_2_local_sandbox_agent] 来自 `chat://runtime/sess_77s1krn3mxge9txs#step_2_local_sandbox_agent` 的原始符号切片。

## 原始切片明细

## A 组勘探完成（只读，未写任何文件）

### 0. 根目录事实校正（影响后续页面构建）
| 文件 | 行数 | 实质 |
|---|---|---|
| `/sources/infra/__init__.py` | 77 | 真门面：`os.environ.setdefault("PYTHONUTF8","1")` 副作用 + 重导出 21 个公共符号 |
| `/sources/infra/adapters.py` | 4 | **兼容门面**，实现已迁至 `infra/llm/adapters.py` |
| `/sources/infra/deepagent_runtime.py` | 15 | **兼容门面**，实现已拆至 `infra/deepagent/` 子包 |
| `/sources/infra/exceptions.py` | 122 | 异常分类体系（叶子模块，零内部依赖） |
| `/sources/infra/registry_exception_mapper.py` | 199 | 异常→失败元数据映射引擎 |
| `/sources/infra/default_exception_specs.py` | 93 | 声明式映射规则表（第三方异常开箱规则） |
| `/sources/infra/quality_evaluator.py` | 75 | L1 快筛 + L2 异步语义评分 |
| `/sources/infra/sanitization_pipeline.py` | 64 | 输入脱敏管道 + 网关 JSON 容错修复 |

### 1. 对外契约与入口符号（durable `path:symbol()`）
- 公共门面：`infra/__init__.py:__all__`（观测 5 / 适配 2 / 异常 6 / 后端 5 / 技能 2 / MCP 1 / deepagent 4）
- 模型适配门面：`infra/adapters.py:LangChainStructuredAdapter`、`infra/adapters.py:HybridLangChainAdapter`
- 深智能体门面：`infra/deepagent_runtime.py:DeepWorkerSpec`、`:DeepAgentRuntimeFactory`、`:DeepAgentWorkerRunner`、`:extract_chat_models()`
- 异常契约：`infra/exceptions.py:AgentBusinessError.error_code`、`:user_friendly_hint`、`:to_failure_metadata()`；子类 `:LowConfidenceIntentError()`、`StructuredOutputError()`、`ModelServiceUnavailableError()`、`KnowledgePipelineError()`、`SkillAccessDeniedError()`
- 映射引擎：`infra/registry_exception_mapper.py:RegistryExceptionMapper.__call__()`、`:register_rule()`、`:register_spec()`、`:register_specs()`（均返回 `self` 支持链式）
- 规则表：`infra/default_exception_specs.py:DEFAULT_EXCEPTION_SPECS`（`Tuple[ExceptionMappingSpec, ...]`）
- 质量：`infra/quality_evaluator.py:TwoStageQualityEvaluator.register_rule(key, fn)`
- 脱敏：`infra/sanitization_pipeline.py:InputSanitizationPipeline()`、`:LenientJsonPayloadRepairer()`

### 2. 三条链路
**① 异常分类与映射链路**：业务抛 `AgentBusinessError` 子类（自带 `error_code`/`user_friendly_hint`/raw_output）→ `RegistryExceptionMapper.__call__(exc)` → `_iter_exception_chain()` 遍历 `__cause__`/`__context__` 链（支持异常链穿透）→ `_match_exception()` 按 spec 的 `exc_types` 选规则 → `_extract_raw_output()` 抓原始输出 + 可选 `metadata_extractor` → `_build_metadata()` 渲染消息模板/静态元数据 → `_sanitize_and_truncate()` 收口（截断 + 敏感信息清理）。`DEFAULT_EXCEPTION_SPECS` 内置 `httpx` 族、`asyncio.TimeoutError`、langchain `OutputParserException` 规则；装配示例见 `README.md:297-300`。

**② 质量评估链路（L1/L2）**：`ItemT` + 注册规则 `key→HeuristicRuleFn` → L1 零 Token 前置快筛（命中即短路，省一次模型调用）→ L2 `Awaitable` 异步语义深度评分（评分调用由调用方注入）→ 分值钳制 → 输出判决。实现 `protocols.evaluation.QualityEvaluatorProtocol[ItemT]`。

**③ 脱敏链路**：`InputSanitizationPipeline`（`RunnableLambda`/`RunnableSerializable` 管道编排，正则 + JSON 节点）实现 `InputSanitizerProtocol`，在 bridge 中以 `sanitizer or InputSanitizationPipeline()` 懒装配做入站清洗；`LenientJsonPayloadRepairer` 实现 `RawPayloadRepairerProtocol`，对网关字节流做 JSON 容错修复，与映射器的 `_extract_raw_output` 上下游配对。

### 3. 模块间依赖边（grep 实证）
- `deepagent/factory.py:21-22` → `RegistryExceptionMapper`、`InputSanitizationPipeline`
- `deepagent/middlewares/bridge.py:11,13,14,70` → `AgentBusinessError`、`RegistryExceptionMapper`、`InputSanitizationPipeline`
- `llm/strategies/backup_failover.py:22` → `ModelServiceUnavailableError`
- `default_exception_specs` →（类型）`ExceptionMappingSpec`；被 README 装配示例消费，仓内无运行时代码注册
- **方向结论**：`exceptions.py` 为最底层叶子；`registry_exception_mapper` 依赖它并聚合 `default_exception_specs`；`sanitization_pipeline` 与 `quality_evaluator` 为独立叶子，仅被 `deepagent` 层消费（后者**仓内零消费者**）；两个门面文件指向上层真实实现，架构页须双向标注
- **仓外契约边（需标 external）**：`protocols.evaluation`、`protocols`（raw payload/recovery）——工作区 `/sources` 下未找到 `protocols/`、`schemas/` 包源码

### 4. 页面候选与视图归属建议
| # | 页面候选 | 视图归属 |
|---|---|---|
| 1 | infra 包总览（`__all__` 21 符号 + UTF8 副作用） | 总览 overview |
| 2 | 依赖拓扑与门面/实现分离（adapters→llm、deepagent_runtime→deepagent、仓外 protocols） | 架构 architecture |
| 3 | 异常分类体系（6 类 + 元数据契约） | 子模块 submodule |
| 4 | 异常映射链路（mapper + specs，含异常链遍历） | 流程 flow |
| 5 | 输入脱敏与 JSON 容错修复管道 | 子模块 submodule |
| 6 | 两段式质量评估（L1 快筛/L2 异步评分） | 子模块 submodule |
| 7 | 兼容门面指针页（adapters / deepagent_runtime） | 架构 architecture（指针页） |
| 8 | 风险：`quality_evaluator` 仓内零消费者、`protocols/schemas` 仓外契约漂移、`__init__` 导入副作用 | 风险 risk |

### 5. 待复核项（供下游切片页写作时定稿，勿直接引用为结论）
- `ExceptionMappingSpec` / `ExceptionRule` 的精确字段名（推断含 `exc_types`、`error_code`、`message_template`、`user_friendly_hint`、`static_metadata`、`metadata_extractor`、`formatter`）与 `RegistryExceptionMapper.__call__()` 返回类型；
- `__init__.py` 门面文档头写作 `/core/exceptions.py`、`/infra/...` 混用，旧路径痕迹需在风险页标注；
- 视图键名/`frontmatter` 以 `okl-authoring` 五视图契约为准，上表仅为归属建议。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
