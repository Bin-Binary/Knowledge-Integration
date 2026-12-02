# /components/agents/knowledge_agent.py
import logging
import uuid
from typing import Any, AsyncIterator, Optional

from components.agents.registry import AgentPluginCatalog
from components.internal_knowledge import (
    InternalKnowledgeEngineProtocol,
    PipelineEnvelope,
    ResolutionOutcome,
    ResolveProblem,
)
from infra import log_execution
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


@AgentPluginCatalog.register_plugin(
    agent_id="knowledge_agent",
    description="内置知识库深度采集与归档器（仅限明确要求存入内置 knowledge_vault 时直达调用）",
    plannable=False,
    default_llm_role="knowledge",
)
class KnowledgeAgent(AgentProtocol):
    """
    知识库主动学习与沉淀领域执行器（实现 AgentProtocol）：
    - 内置纯领域防腐层（ACL）：负责通用执行协议 (RouteContext/AgentResponse) 与
      知识引擎领域模型 (PipelineEnvelope) 的双向无损转换，零耦合 MasterAgentState。
    """

    def __init__(
        self,
        llm_client: Any = None,
        knowledge_engine: Optional[InternalKnowledgeEngineProtocol] = None,
        max_iterations: int = 2,
    ) -> None:
        # llm_client 保留以兼容 build_agent_registry 的默认签名注入约定
        _ = llm_client
        if knowledge_engine is None:
            raise ValueError("KnowledgeAgent 初始化失败：必须注入 knowledge_engine 实例。")
        self._engine = knowledge_engine
        self._max_iterations = max_iterations

    @property
    def agent_id(self) -> str:
        return "knowledge_agent"

    def _to_envelope(
        self, context: RouteContext, decision: RouteDecision
    ) -> PipelineEnvelope:
        """【入站纯领域防腐层】RouteContext + RouteDecision -> PipelineEnvelope"""
        slot_topic = (
            decision.params.get("topic")
            or decision.params.get("raw_arg")
            or decision.params.get("primary_query")
        )
        problem_text = (slot_topic or context.current_input).strip()
        run_id = uuid.uuid4().hex[:12]

        return PipelineEnvelope(
            trace_id=f"kn_{run_id}",
            max_iterations=self._max_iterations,
            problem_resolution=ResolveProblem(
                problem_id=f"learn_{run_id}",
                problem=problem_text or "未指定明确知识沉淀课题",
                agent_id=context.session_id,
            ),
        )

    def _to_agent_response(self, envelope: PipelineEnvelope) -> AgentResponse:
        """【出站纯领域防腐层】PipelineEnvelope -> AgentResponse"""
        resolution = envelope.problem_resolution
        has_answer = (
            resolution is not None
            and resolution.outcome in (ResolutionOutcome.SUCCESS, ResolutionOutcome.PARTIAL)
            and bool(resolution.resultant_situation)
        )
        summary = (
            resolution.resultant_situation
            if has_answer
            else "已完成本轮知识切片归档，但暂未形成完整解答。"
        )

        return AgentResponse(
            status=AgentStatus.COMPLETED,
            final_answer=summary,
            steps=[
                AgentStep(
                    step_index=1,
                    thought="已完成外部资料采集、结构化切片评估与四层知识库归档",
                    action="internal_knowledge_deep_learn",
                    observation=f"outcome={resolution.outcome.value if resolution else 'UNKNOWN'}",
                )
            ],
            metadata={
                "envelope_trace_id": envelope.trace_id,
                "outcome": resolution.outcome.value if resolution else None,
            },
        )

    @log_execution("KnowledgeAgent.run")
    async def run(
        self, context: RouteContext, decision: RouteDecision
    ) -> AgentResponse:
        envelope = self._to_envelope(context, decision)
        final_env = await self._engine.execute(envelope)
        return self._to_agent_response(final_env)

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        yield AgentStep(
            step_index=1,
            thought="正在启动知识闭环引擎进行资料采集与结构化沉淀...",
            action="internal_knowledge_deep_learn",
        )
        response = await self.run(context, decision)
        yield AgentToken(content=response.final_answer)
        yield response
