# /components/agents/root_cause_diagnosis_agent.py
"""问题根因定位 Agent：通过 DeepAgentWorkerRunner 驱动根因定界与知识召回。"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Optional
from pydantic import ValidationError

from components.agents.registry import AgentPluginCatalog
from components.agents.root_cause_report import build_steps, render_answer
from components.agents.root_cause_source import incident_id_of, resolve_log_target
from components.incident_triage import (
    FrameVaultBridge,
    TriageEngine,
    default_config_dir,
    load_taxonomy,
)
from components.log_slicing import render_slices, slice_log_file, slice_log_text
from infra.deepagent.runner import DeepAgentWorkerRunner
from infra.deepagent.spec import DeepWorkerSpec
from protocols.integration import ToolRegistryProtocol
from schemas import (
    AgentResponse,
    AgentStatus,
    AgentStep,
    AgentToken,
    RouteContext,
    RouteDecision,
)

logger = logging.getLogger(__name__)

MAX_INLINE_LOG_CHARS = 120_000
MAX_LEDGER_DIGEST_CHARS = 8000

_CLARIFY_PROMPT = (
    "未定位到有效的日志文件或日志正文。请确认日志路径（如 `download/erro-logs/xxx.log`）"
    "已写入工作区，或直接粘贴构建 / 测试 / 部署日志正文。"
)

_DIAGNOSIS_SYSTEM_PROMPT = """你是故障定界与根因定位执行器（Deterministic Triage & RCA Executor）。前置流水线已完成日志降载切片与确定性规则匹配，并将【日志台账】与【关键日志切片证据】注入当前上下文。

### 核心执行原语（Semantic Compression Tokens）
1. **沙箱隔离与零探测原则（Sandbox Isolation & Zero-Probe）**：严禁调用 `ls` / `glob` / `read_file` / `memory__search` 探测文件路径。所有证据均已通过上下文传递。
2. **上下文透传与确定性投影（Context Pass-Through & Deterministic Projection）**：直接将前置引擎的定界结果投影为最终诊断报告，禁止偏离已知证据进行发散推演。
3. **按需知识水合（On-Demand Knowledge Hydration）**：仅当【日志台账】明确缺失领域架构约束或组件错误码映射时，调用 `knowledge__activate_prefix` 与 `knowledge__read_refs`；若证据已完备，执行**零工具调用直出（Zero-Tool Direct Emission）**。
4. **领域标识符本地化映射（Domain Identifier Localization）**：所有内部枚举标识符（如 `artifact_missing` / `Artifact_Missing`）必须映射为中文故障大类名称，**严禁出现任何英文状态机枚举名**。
5. **输出契约强制收敛与思维链剥离（Strict Output Schema & Zero-CoT Leakage）**：严禁输出任何分析过程、思考独白、开场白、总结寒暄或多余空行。最终响应必须且只能严格匹配下方四段式模板与示例格式。
6. **篇幅严格受限**：【问题分类】限 1 行；【根因】限 2 行（一句话因果链 + 1 行核心报错）；【关键报错片段】最多摘录 3 行；【修复建议】最多 3 条，总字数严格控制在 500 字以内。

### 输入约定
- 若输入以 `/root_cause_diagnosis ` 或 `/diagnose ` 开头，执行命令前缀剥离（Prefix Stripping）。

### 强制输出模板（严格按以下四个标题与标点输出，不得增删模块或修改标点）
【问题分类】
`命中框架的中文名称`，<单行高度概括的故障现象与核心错误码>

【根因】
<一句话直击根本原因的因果链描述，不超过80字>：
<直接导致故障的核心异常堆栈或错误日志原句>

【关键报错片段】
<从【关键日志切片证据】中提取的1~3行最具代表性的原始报错日志，保留时间戳、线程名与异常栈，禁止伪造或篡改原文>

【修复建议】
1. <最高优先级止血/修复动作，直接给出具体配置修改、路径核对或命令>
2. <次优先级排查/清理动作>
3. <长效预防或重试策略优化建议>

### 严格输出格式示例（请完全对齐以下排版、反引号、全角逗号与行间距）
【问题分类】
`命中框架的中文名称`，命中框架的中文名称：xxxx

【根因】
xxxx，触发xxx且xx，导致xx任务失败：
[Exception] Error Cause: The request address is incorrect; Error Desc: Invalid path (...) for the version (OceanStor_Pacific_9920 V800R001C50)

【关键报错片段】
[2026/10/30 02:48:26.987 GMT+08:00] [thread-worker-artifact-info-1] - status code: 404, url: https://huawei.com
[2026/10/30 02:48:27.440 GMT+08:00] [thread-worker-artifact-info-1] - [Exception] Error Cause: The request address is incorrect; Error Desc: Invalid path (...) for the version (OceanStor_Pacific_9* V8*R0...)

【修复建议】
1. xxx：xxx
2. xxx：xxx
3. xxx：xxx

### 规则
1. 禁止照抄`格式示例`作为输出内容
"""



def _ledger_digest(slices: list) -> str:
    for item in slices:
        if str(getattr(item, "anchor", "")).startswith("spec_summary"):
            return str(getattr(item, "text", ""))[:MAX_LEDGER_DIGEST_CHARS]
    return ""


def _localize(text: str, taxonomy: Any) -> str:
    labels = {
        item.problem_type: item.description.split("（")[0]
        for item in getattr(taxonomy, "problem_types", [])
        if getattr(item, "description", "")
    }
    for key, value in labels.items():
        text = text.replace(key, value)
    return text


def _keyword_list(params: Dict[str, Any]) -> list:
    keywords = params.get("keywords")
    if isinstance(keywords, str):
        return [keywords]
    return list(keywords or [])


def _metadata(
    agent_id: str,
    params: Dict[str, Any],
    log_name: str,
    incident_id: str,
    truncated: bool,
    slices: list,
    envelope: Any,
) -> Dict[str, Any]:
    outcome = envelope.classification
    primary = outcome.primary if outcome is not None else None
    return {
        "agent": agent_id,
        "intent": params.get("intent", ""),
        "incident_id": incident_id,
        "log_name": log_name,
        "truncated": truncated,
        "slice_anchors": [item.anchor for item in slices],
        "route_path": outcome.route_path.value if outcome is not None else "",
        "problem_type": primary.problem_type if primary is not None else "",
        "directive": envelope.action_directive.directive if envelope.action_directive else "",
        "diagnostics": dict(envelope.diagnostics),
        "stage_trace": list(envelope.stage_trace),
    }


class _LoopAffineLLM:
    def __init__(self, client: Any, loop: asyncio.AbstractEventLoop) -> None:
        self._client = client
        self._loop = loop

    async def generate_structured(
        self, messages: Any, response_schema: Any, **kwargs: Any
    ) -> Any:
        # 强制开启 JSON Mode（提示词中已自带"输出 JSON:"字样，完全兼容）
        call_kwargs = {"response_format": {"type": "json_object"}, **kwargs}
        max_attempts = 3

        for attempt in range(1, max_attempts + 1):
            try:
                future = asyncio.run_coroutine_threadsafe(
                    self._client.generate_structured(messages, response_schema, **call_kwargs),
                    self._loop,
                )
                return await asyncio.wrap_future(future)
            except ValidationError as exc:
                if attempt == max_attempts:
                    logger.error("[RootCauseAgent] 结构化输出校验最终失败: %s", exc)
                    raise
                logger.warning(
                    "[RootCauseAgent] 检测到模型返回非法 JSON，准备第 %d/%d 次重试: %s",
                    attempt,
                    max_attempts,
                    exc,
                )
                await asyncio.sleep(0.5 * attempt)

class _ScopedToolRegistry:
    """添加这个类的原因：
    传给模型的enriched_len=9237约 4500 tokens），"tokens_prompt": 14468, 剩下的 ~10,000 tokens判断为tools=26的schema描述
    26个工具大量不需要，但tool_registry不能直接置为 None，否则当确实需要检索领域知识（例如命中未知错误码、skip_knowledge=False）时，模型会丢失调用knowledge__* 工具的能力
    按需工具视图：仅暴露白名单前缀（如 knowledge__）的工具，支持动态开关
    """

    def __init__(
        self,
        delegate: ToolRegistryProtocol,
        allowed_prefixes: tuple[str, ...] = ("knowledge__",),
    ) -> None:
        self._delegate = delegate
        self._allowed_prefixes = allowed_prefixes
        self.enabled: bool = True

    async def get_tools_for_agent(self, agent_name: str) -> list[Any]:
        if not self.enabled:
            return []
        tools = await self._delegate.get_tools_for_agent(agent_name)
        return [
            t for t in tools
            if any(getattr(t, "name", "").startswith(p) for p in self._allowed_prefixes)
        ]

    def __getattr__(self, name: str) -> Any:
        return getattr(self._delegate, name)

@AgentPluginCatalog.register_plugin(
    agent_id="root_cause_diagnosis_agent",
    description="问题根因定位执行器：对构建/测试/环境日志做切片降载、确定性故障定界、知识召回与处置指令生成",
    plannable=True,
    default_llm_role="executor",
)
class RootCauseDiagnosisAgent:
    """日志根因定位 Agent：通过 __init__ 参数签名自动注入 workspace_root、knowledge_engine 与 tool_registry。"""

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        knowledge_engine: Any = None,
        workspace_root: Any = None,
    ) -> None:
        self._workspace_root = Path(workspace_root) if workspace_root else None
        self._taxonomy = load_taxonomy(default_config_dir() / "taxonomy.json")
        self._bridge = (
            FrameVaultBridge(knowledge_engine, taxonomy=self._taxonomy)
            if knowledge_engine is not None
            else None
        )
        self._llm_client = llm_client
        self._engine: Any = None
        self._engine_loop: Any = None

        # 包装注入的全量 tool_registry，仅保留 knowledge__ 前缀工具
        self._tool_proxy = (
            _ScopedToolRegistry(tool_registry, allowed_prefixes=("knowledge__",))
            if tool_registry is not None
            else None
        )
        self._runner = DeepAgentWorkerRunner(
            DeepWorkerSpec(
                worker_name="root_cause_diagnosis_agent",
                system_prompt=_DIAGNOSIS_SYSTEM_PROMPT,
                backend_profile="ephemeral",
                enable_shell=False,
                enable_telemetry=True,
                enable_in_task_compaction=True,
            ),
            llm_client=llm_client,
            # 理由见_ScopedToolRegistry注释
            tool_registry=self._tool_proxy,
        )

    def _engine_for(self, loop: asyncio.AbstractEventLoop) -> TriageEngine:
        if self._engine is None or self._engine_loop is not loop:
            # 传 None，TriageEngine 只跑纯确定性规则 + 知识库召回，最终统一由 self._runner 输出四段式报告
            self._engine = TriageEngine(
                taxonomy=self._taxonomy,
                llm_client=None,
                knowledge_bridge=self._bridge,
                evolution_bridge=self._bridge,
            )
            self._engine_loop = loop
        return self._engine

# 不需要自动生成正则规则草稿 禁用LLMClusteringStrategy
    # def _engine_for(self, loop: asyncio.AbstractEventLoop) -> TriageEngine:
    #     if self._engine is None or self._engine_loop is not loop:
    #         llm = (
    #             _LoopAffineLLM(self._llm_client, loop)
    #             if self._llm_client is not None
    #             else None
    #         )
    #         self._engine = TriageEngine(
    #             taxonomy=self._taxonomy,
    #             llm_client=llm,
    #             knowledge_bridge=self._bridge,
    #             evolution_bridge=self._bridge,
    #         )
    #         self._engine_loop = loop
    #     return self._engine

    @property
    def agent_id(self) -> str:
        return "root_cause_diagnosis_agent"

    def apply_budget(self, *, max_rounds: Optional[int] = None) -> None:
        self._runner.apply_budget(max_rounds=max_rounds)

    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        params: Dict[str, Any] = dict(decision.params or {})
        logger.info(
            "[RootCauseAgent] 收到请求 | workspace_root=%s | current_input=%r | params=%s",
            self._workspace_root,
            getattr(context, "current_input", ""),
            params,
        )

        keywords = _keyword_list(params)
        file_path, raw_log, log_name = resolve_log_target(
            params, context, self._workspace_root
        )
        logger.info(
            "[RootCauseAgent] 来源解析完成 | file_path=%s | raw_log_len=%d | log_name=%s",
            file_path,
            len(raw_log),
            log_name,
        )

        # 路径拼接命中文件 -> 调用 slice_log_file；纯文本日志 -> 调用 slice_log_text
        if file_path is not None:
            slices = slice_log_file(file_path, log_name=log_name, keywords=keywords)
            logger.info("[RootCauseAgent] 文件切片完成 | slice_count=%d", len(slices))
            if not slices:
                logger.warning("[RootCauseAgent] 文件切片为空或解码失败: %s", file_path)
                return AgentResponse(
                    status=AgentStatus.NEEDS_INPUT,
                    final_answer=f"日志文件 `{file_path}` 为空或编码不兼容（非 UTF-8），请检查文件内容。",
                    metadata={"agent": self.agent_id, "intent": params.get("intent", "")},
                )
            sliced_text = render_slices(slices)
            truncated = file_path.stat().st_size > MAX_INLINE_LOG_CHARS
            body = sliced_text
            incident_id = incident_id_of(params, f"{file_path}:{sliced_text[:2000]}")
        elif raw_log:
            slices = slice_log_text(raw_log, log_name=log_name, keywords=keywords)
            logger.info("[RootCauseAgent] 文本切片完成 | slice_count=%d", len(slices))
            sliced_text = render_slices(slices)
            truncated = len(raw_log) > MAX_INLINE_LOG_CHARS
            body = raw_log if not truncated else sliced_text
            incident_id = incident_id_of(params, raw_log)
        else:
            logger.warning(
                "[RootCauseAgent] 未命中有效路径或日志正文，返回 NEEDS_INPUT | resolved_root=%s",
                self._workspace_root.resolve() if self._workspace_root else None,
            )
            return AgentResponse(
                status=AgentStatus.NEEDS_INPUT,
                final_answer=_CLARIFY_PROMPT,
                metadata={"agent": self.agent_id, "intent": params.get("intent", "")},
            )

        engine = self._engine_for(asyncio.get_running_loop())
        hints = {"ledger_digest": _ledger_digest(slices)}
        source_label = str(params.get("source") or (str(file_path) if file_path else ""))
        logger.info("[RootCauseAgent] 开始执行确定性定界 | incident_id=%s", incident_id)
        envelope = await asyncio.to_thread(
            engine.triage,
            body,
            incident_id,
            source_label,
            hints,
        )
        deterministic_report = _localize(
            render_answer(envelope, slices), self._taxonomy
        )
        logger.info(
            "[RootCauseAgent] 定界完成 | route_path=%s | problem_type=%s",
            envelope.classification.route_path.value if envelope.classification else "",
            envelope.classification.primary.problem_type if (envelope.classification and envelope.classification.primary) else "",
        )

        enriched_input = (
            f"用户原始请求：{context.current_input}\n\n"
            f"### 【日志台账】（日志：{log_name}，事件ID：{incident_id}）\n"
            f"{deterministic_report}\n\n"
            f"### 【关键日志切片证据】\n"
            f"{sliced_text[:MAX_LEDGER_DIGEST_CHARS]}"
        )
        # 兼容 Pydantic v2 / v1 / dataclass / 普通对象
        if hasattr(context, "model_copy"):
            runner_context = context.model_copy(update={"current_input": enriched_input})
        elif hasattr(context, "copy"):
            runner_context = context.copy(update={"current_input": enriched_input})
        else:
            import copy
            runner_context = copy.copy(context)
            runner_context.current_input = enriched_input

        logger.info("[RootCauseAgent] 调用 DeepAgentWorkerRunner | enriched_len=%d", len(enriched_input))
        if self._tool_proxy is not None:
            # 当路由传 skip_knowledge=True 时直接返回 []；否则仅暴露 knowledge__* 工具
            self._tool_proxy.enabled = not bool(params.get("skip_knowledge", False))

        response = await self._runner.run(runner_context)
        final_text = _localize(
            response.final_answer or deterministic_report, self._taxonomy
        )

        return AgentResponse(
            status=AgentStatus.COMPLETED,
            final_answer=final_text,
            steps=[*build_steps(envelope), *response.steps],
            metadata={
                **response.metadata,
                **_metadata(
                    self.agent_id,
                    params,
                    log_name,
                    incident_id,
                    truncated,
                    slices,
                    envelope,
                ),
            },
        )

    async def stream(
        self,
        context: RouteContext,
        decision: RouteDecision,
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        response = await self.run(context, decision)
        for step in response.steps:
            yield step
        yield response
