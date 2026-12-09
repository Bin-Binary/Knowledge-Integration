---
info_id: "info_32f6aad2d47febda"
cognizer_id: "working_memory_agent"
topic: "deepagent_core_and_middleware_evidence"
source: "chat://runtime/sess_77s1krn3mxge9txs#deepagent_core_and_middleware_evidence"
trace_id: "tr_tmpjwg1wmxgea6jm"
---

# sess_77s1krn3mxge9txs (deepagent_core_and_middleware_evidence)

## 核心摘要

> [!abstract] 一句话摘要
> [deepagent_core_and_middleware_evidence] 来自 `chat://runtime/sess_77s1krn3mxge9txs#deepagent_core_and_middleware_evidence` 的原始符号切片。

## 原始切片明细

<!-- summary: deepagent 四件套(factory/runner/spec/subagents)+两层middlewares交接契约、钩子挂载点与README漂移证据 -->
# B组勘探证据：sources/infra/deepagent

## 1. 组件关系（可引用源码）
- `deepagent/__init__.py`（10 行）仅导出 4 个符号：`DeepWorkerSpec`、`DeepAgentRuntimeFactory`、`DeepAgentWorkerRunner`、`extract_chat_models`。
- 依赖方向：factory → spec + subagents + BackendFactory + DeepAgentSkillLoader + InputSanitizationPipeline + RegistryExceptionMapper；subagents → middlewares（注册中心）；runner 消费 factory 产出的 CompiledStateGraph。

## 2. factory.py（134 行）：DeepAgentRuntimeFactory.build_worker
签名：`@classmethod @async @log_execution("DeepAgentRuntime.build_worker") build_worker(spec, *, primary_model, backup_model=None, tool_registry=None, skill_catalog=None, exception_mapper=None, sanitizer=None, checkpointer=None, extra_tools=()) -> CompiledStateGraph`
构建时序（关键证据）：
1. `_ = backup_model` 显式丢弃后续容灾已下沉到 ResilientChatModel，参数仅向后兼容（factory.py L62 附近）。
2. `BackendFactory.create(profile=spec.backend_profile, workspace_root, allowed_roots or None, extra_rules=spec.extra_path_rules, enable_shell, shell_timeout_sec)`。
3. 工具装配：`tool_registry.get_tools_for_agent(spec.worker_name)` + `extra_tools` → `_filter_non_conflicting_tools()` 剔除 `DEEPAGENTS_RESERVED_TOOL_NAMES`（ls/read_file/write_file/edit_file/glob/grep/execute/task/write_todos）冲突项并 WARNING。
4. `effective_ws = spec.workspace_root if spec.backend_profile != "ephemeral" else None`（ephemeral 屏蔽工作区）。
5. `DeepAgentSkillLoader(skill_catalog).get_skill_dirs_for_agent(worker_name, extra_dirs=spec.skills_dirs, workspace_root=effective_ws)`。
6. `load_agents_contract(effective_ws)` → 拼接到 system_prompt 尾部（`f"{spec.system_prompt}\n\n{agents_contract}"`）。
7. `build_worker_middlewares(..., max_rounds=55)`（主智能体硬编码 55 轮）。
8. `prepare_subagents(spec, safe_tools, effective_ws, agents_contract, sanitizer, exception_mapper)`。
9. `create_deep_agent(model=primary_model, tools=safe_tools, system_prompt=effective_system_prompt, middleware=middlewares, subagents=prepared_subagents, skills=resolved_skills or None, interrupt_on=dict(spec.local_interrupt_on) or None, checkpointer=checkpointer if spec.local_interrupt_on else None, backend=backend, name=spec.worker_name)`。
注意：checkpointer 仅在 local_interrupt_on 非空时注入（HITL 与持久化绑定）。
观测：logger.info 输出 backend/shell/tools/skills/subagents/agents_md 计数。

## 3. spec.py（100 行）：DeepWorkerSpec 契约
- `DEEPAGENTS_RESERVED_TOOL_NAMES` = frozenset{ls, read_file, write_file, edit_file, glob, grep, execute, task, write_todos}
- `SUBAGENT_INHERITED_READONLY_TOOLS` = frozenset{git__log, git__show_batch, git__status_diff, skill__read_doc, think__reflect_and_plan, memory__store_note, memory__search, memory__read_refs}
- `extract_chat_models(llm_client) -> (BaseChatModel, Optional[BaseChatModel])`：ResilientChatModel 直接透传(零嵌套)；否则最多 5 层剥离 `_primary`/`_backup`/`_inner`，取 `chat_model`；非 BaseChatModel 抛 TypeError；最终包 `ResilientChatModel(primary, backup)`。
- `DeepWorkerSpec(BaseModel)`：`model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)`（不可变配置）。字段与默认值：worker_name, system_prompt, backend_profile="ephemeral", workspace_root=None, allowed_roots=(), extra_path_rules=(), enable_shell=False, shell_timeout_sec=60.0, skills_dirs=(), internal_subagents=(), local_interrupt_on={}, enable_telemetry=True, max_rounds=10, recursion_limit=120, enable_in_task_compaction=True, in_task_keep_recent=12。

## 4. subagents.py（149 行）：子智能体派生
- `load_agents_contract(workspace_root)`：读 `{effective_ws}/AGENTS.md`，渲染 `{{WORKSPACE_ROOT}}`（resolve 后路径）与 `{{OS_NAME}}`（platform.system()）；缺失则 WARNING 返回 ""；空 ws 返回 ""。
- `build_worker_middlewares(*, scoped_name, spec, effective_ws, sanitizer, exception_mapper, max_rounds=None, order=DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER)`：构造 `MiddlewareBuildContext` → `DeepAgentMiddlewareRegistry.build_pipeline(ctx, order=order)`（声明式注册中心，主/子智能体共用一条洋葱链）。
- `prepare_subagents(...) -> Optional[List[Dict]]`：
  a. `inherited_readonly_tools` = safe_tools 中命中 SUBAGENT_INHERITED_READONLY_TOOLS 者；
  b. 若已有 subagent_list 且无 `general-purpose`，自动追加内置通用并发子智能体（提示词要求同轮并发 read_file 与 write_file 落盘虚拟路径，仅回文件清单+摘要）；
  c. 每个子智能体：显式 model 经 `extract_chat_models` 归一化；无 `middleware` 时以 `scoped_name=f"{spec.worker_name}/{sa_name}"`、`max_rounds=14`（子智能体硬编码 14 轮）、`order=sa_copy.pop("middleware_order", DEFAULT)` 构建**独立**中间件链；
  d. system_prompt 追加 agents_contract 后缀；tools 缺省继承只读工具集，显式列表支持 BaseTool 或按名称从 tool_by_name 解析。

## 5. 两层 middlewares 的职责边界（关键结论）
- 实现层：`infra/deepagent/middlewares/`（__init__.py 76 行 + registry.py 64 行 + bridge.py 150 + context_window.py 252 + telemetry.py 142 + tool_sanitizer.py 112）。
- 兼容门面层：`infra/middlewares/` 仅 4 个薄 re-export 文件，全部标注「向后兼容门面：实际实现已迁移至 infra.deepagent.middlewares.*」：
  - deepagent_bridge.py(12L) → DeepAgentExecutionError / DeepAgentGuardMiddleware / map_deepagent_exception
  - deepagent_context_window.py(8L) → DeepAgentContextWindowMiddleware / compact_tool_messages
  - deepagent_telemetry.py(5L) → DeepAgentTelemetryMiddleware
  - deepagent_tool_sanitizer.py(8L) → DeepAgentToolSanitizerMiddleware / normalize_to_virtual_path
  （`infra/middlewares/` 无 __init__.py，属遗留命名空间兼容壳）
- 钩子挂载点（grep `async def a` 实测行号）：
  - bridge.py: `abefore_agent` L73、`awrap_model_call` L97、`awrap_tool_call` L110
  - telemetry.py: `abefore_agent` L71、`awrap_model_call` L76、`awrap_tool_call` L91
  - context_window.py: `awrap_model_call` L135（仅模型调用环）
  - tool_sanitizer.py: `awrap_tool_call` L107（仅工具环，路径归一化）
  - registry.py: 声明式登记 + 按 order 组装洋葱链；`__init__.py` 暴露 DEFAULT_DEEPAGENT_MIDDLEWARE_ORDER / DeepAgentMiddlewareRegistry / MiddlewareBuildContext / AgentMiddleware

## 6. bridge.py 语义
- `DeepAgentExecutionError(AgentBusinessError)`：携带不可变 FailureContext（category→error_code，metadata.user_friendly_hint→hint，raw_output 透传）。
- `map_deepagent_exception(exc, *, mapper, worker_name, user_query=None, extra_metadata=None)`：已是 DeepAgentExecutionError 则幂等返回；否则 mapper(exc, trace_id=get_current_trace_id(), failed_stage=worker_name, user_query, extra_metadata)。
- `DeepAgentGuardMiddleware` 三职责：abefore_agent 清洗最新 HumanMessage（asanitize，保留 id/name/additional_kwargs，返回 {"messages": [...]}）；awrap_model_call/awrap_tool_call 异常边界——`GraphInterrupt`/`Interrupt` 按类名放行 re-raise；`UnicodeError` 在工具环被转为 ToolMessage `[TOOL_ERROR] ...请缩小检索范围（指定具体子目录 path 或 glob 参数）后重试`（不中断图）；其余经 `_raise_mapped_if_configured` 标准化抛出（mapper 为空则原样 re-raise）。

## 7. README 漂移（文档 vs 代码，需在知识库标注）
- README(330 行) 描述为「单体 DeepAgent 运行时引擎与可拔插切面体系」，含架构定位/设计原则章节；
- 文档口径 vs 实测：子智能体轮次 文档 8 / 代码 `max_rounds=14`；recursion_limit 文档 80 / spec 实为 120；max_rounds 文档默认 10 与 spec 一致但 factory 主智能体硬编码 55 —— 三处以代码为准。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
