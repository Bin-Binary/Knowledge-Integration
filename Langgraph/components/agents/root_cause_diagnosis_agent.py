# /components/agents/root_cause_diagnosis_agent.py
"""问题根因定位 Agent：把 incident_triage 确定性引擎接入统一意图 / 路由 / 代理体系。

职责边界（只做适配，不做业务判断）：
- 日志来源解析下沉 components.agents.root_cause_source（正文 / 工作区路径 / 画像三入口）
- 超大日志经 components.log_slicing 降载，并保留切片锚点作为证据坐标
- 调用 TriageEngine 走「故障定界 -> 知识召回 -> 处置指令 -> 演进拟议」流水线
- 结果渲染与轨迹构建下沉 components.agents.root_cause_report
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, AsyncIterator, Dict

from components.agents.registry import AgentPluginCatalog
from components.agents.root_cause_report import build_steps, render_answer
from components.agents.root_cause_source import (
    incident_id_of,
    looks_like_log,
    missing_source_hint,
    read_workspace_log,
    resolve_log_source,
)
from components.incident_triage import (
    FrameVaultBridge,
    TriageEngine,
    default_config_dir,
    load_taxonomy,
)
from components.log_slicing import render_slices, slice_log_text
from protocols import AgentProtocol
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
    "未收到可分析的日志正文。请直接粘贴构建 / 测试 / 部署日志，"
    "或使用 `/diagnose <日志正文>`、`/diagnose <工作区日志路径>` 显式指定。"
)


def _ledger_digest(slices: list) -> str:
    """从切片中提取结构化台账摘要，作为 AI 兜底的输入依据。

    切片层 error_window 会产出 `spec_summary` 卡片，内含 L0/L3 量化画像、
    L2 环境依赖基线与 L4 错误签名时间线（首条即首要嫌疑根因）。直接送这条
    摘要给 AI，比裸错误行信息密度高得多，AI 才能给出可用的根因。
    """
    for item in slices:
        if str(getattr(item, "anchor", "")).startswith("spec_summary"):
            return str(getattr(item, "text", ""))[:MAX_LEDGER_DIGEST_CHARS]
    return ""


def _localize(text: str, taxonomy: Any) -> str:
    """把正文里的英文大类标识统一替换为中文名，用户侧不出现 artifact_missing 这类内部枚举"""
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


class _LoopAffineLLM:
    """把工作线程内发起的 LLM 协程调度回主事件循环执行。

    TriageEngine 是同步引擎，在 asyncio.to_thread 内调用 LLM 时会各自 asyncio.run 新建
    并关闭事件循环；共享的异步客户端连接池绑定在创建它的循环上，跨循环复用会抛
    Event loop is closed。此处让所有网络 I/O 始终回到同一个主循环执行。
    """

    def __init__(self, client: Any, loop: asyncio.AbstractEventLoop) -> None:
        self._client = client
        self._loop = loop

    async def generate_structured(
        self, messages: Any, response_schema: Any, **kwargs: Any
    ) -> Any:
        future = asyncio.run_coroutine_threadsafe(
            self._client.generate_structured(messages, response_schema, **kwargs),
            self._loop,
        )
        return await asyncio.wrap_future(future)


@AgentPluginCatalog.register_plugin(
    agent_id="root_cause_diagnosis_agent",
    description="问题根因定位执行器：对构建/测试/环境日志做确定性故障定界、知识召回与处置指令生成",
    plannable=True,
    default_llm_role="executor",
)
class RootCauseDiagnosisAgent(AgentProtocol):
    """日志根因定位执行节点（确定性链判定大类，AI 负责组织本次话术与未知指纹拟议）"""

    def __init__(
        self,
        llm_client: Any = None,
        knowledge_engine: Any = None,
        workspace_root: str = ".",
    ) -> None:
        self._workspace_root = Path(workspace_root).resolve()
        self._taxonomy = load_taxonomy(default_config_dir() / "taxonomy.json")
        self._bridge = (
            FrameVaultBridge(knowledge_engine, taxonomy=self._taxonomy)
            if knowledge_engine is not None
            else None
        )
        self._llm_client = llm_client
        self._engine: Any = None
        self._engine_loop: Any = None

    def _engine_for(self, loop: asyncio.AbstractEventLoop) -> TriageEngine:
        """按事件循环缓存引擎：既复用阶段解析结果，又保证 LLM 协程回到同一循环执行"""
        if self._engine is None or self._engine_loop is not loop:
            llm = (
                _LoopAffineLLM(self._llm_client, loop)
                if self._llm_client is not None
                else None
            )
            self._engine = TriageEngine(
                taxonomy=self._taxonomy,
                llm_client=llm,
                knowledge_bridge=self._bridge,
                evolution_bridge=self._bridge,
            )
            self._engine_loop = loop
        return self._engine

    @property
    def agent_id(self) -> str:
        return "root_cause_diagnosis_agent"

    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        params: Dict[str, Any] = dict(decision.params or {})
        raw_log, log_name = resolve_log_source(params, context, self._workspace_root)
        if not looks_like_log(raw_log):
            hint = missing_source_hint(params, context, self._workspace_root)
            return AgentResponse(
                status=AgentStatus.NEEDS_INPUT,
                final_answer=f"{_CLARIFY_PROMPT}\n\n{hint}" if hint else _CLARIFY_PROMPT,
                metadata={"agent": self.agent_id, "intent": params.get("intent", "")},
            )

        slices = slice_log_text(raw_log, log_name=log_name, keywords=_keyword_list(params))
        body = raw_log if len(raw_log) <= MAX_INLINE_LOG_CHARS else render_slices(slices)
        incident_id = incident_id_of(params, raw_log)
        engine = self._engine_for(asyncio.get_running_loop())
        hints = {"ledger_digest": _ledger_digest(slices)}
        envelope = await asyncio.to_thread(
            engine.triage,
            body,
            incident_id,
            str(params.get("source") or ""),
            hints,
        )
        return AgentResponse(
            status=AgentStatus.COMPLETED,
            final_answer=_localize(render_answer(envelope, slices), self._taxonomy),
            steps=build_steps(envelope),
            metadata=_metadata(self.agent_id, params, log_name, incident_id, raw_log, slices, envelope),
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


def _metadata(
    agent_id: str,
    params: Dict[str, Any],
    log_name: str,
    incident_id: str,
    raw_log: str,
    slices: list,
    envelope: Any,
) -> Dict[str, Any]:
    """统一可观测元数据：保留定界结论、处置指令与诊断轨迹供下游审计与规划复用"""
    outcome = envelope.classification
    primary = outcome.primary if outcome is not None else None
    return {
        "agent": agent_id,
        "intent": params.get("intent", ""),
        "incident_id": incident_id,
        "log_name": log_name,
        "truncated": len(raw_log) > MAX_INLINE_LOG_CHARS,
        "slice_anchors": [item.anchor for item in slices],
        "route_path": outcome.route_path.value if outcome is not None else "",
        "problem_type": primary.problem_type if primary is not None else "",
        "directive": envelope.action_directive.directive if envelope.action_directive else "",
        "diagnostics": dict(envelope.diagnostics),
        "stage_trace": list(envelope.stage_trace),
    }