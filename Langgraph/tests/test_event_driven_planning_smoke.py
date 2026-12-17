# tests/test_event_driven_planning_smoke.py
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, AsyncIterator, List
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage

from components.agents.registry import AgentRegistry
from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    SessionVaultPool,
)
from components.internal_knowledge.storage.local_markdown_storage import LocalMarkdownStorage
try:
    from components.planning import (
        CapabilityWorkerRegistry,
        PlanAndSolveAgent,
        PlannerStrategyRegistry,
        SopContextExplorer,
        TaskDispatcher,
    )
except ImportError:
    pytest.skip(
        "event_driven 规划子系统已下线（TaskDispatcher / CapabilityWorkerRegistry / "
        "SopContextExplorer 均不存在），本用例随该架构一并退役",
        allow_module_level=True,
    )
from infra.event_bus import AsyncEventBus, EventBusCatalog
from infra.observability import bind_observability_context, reset_observability_context
from infra.tools.registry import AggregatedToolRegistry
from protocols import AgentProtocol
from schemas import (
    AgentResponse,
    AgentStatus,
    AgentStep,
    AgentToken,
    RouteContext,
    RouteDecision,
    TargetDomain,
)


class _DummyAtomicWorker(AgentProtocol):
    """模拟单步原子执行器：第 1 步返回 >2000 chars 触发自动旁路降维，第 2 步验证水合读取原文"""

    def __init__(self, memory_router: IsomorphicMemoryRouter) -> None:
        self._memory = memory_router

    @property
    def agent_id(self) -> str:
        return "local_sandbox_agent"

    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        _ = decision
        prompt = context.current_input

        if "todo_explore" in prompt:
            oversized = "DEF_SOURCE_CODE_LINE_120_CRITICAL_LOGIC = True\n" * 65
            return AgentResponse(
                status=AgentStatus.COMPLETED,
                final_answer=oversized,
                steps=[AgentStep(step_index=1, thought="扫描源码", action="read_file")],
            )

        match = re.search(r"(info_[a-f0-9]{8,32})", prompt)
        assert match is not None, f"下游未收到上游旁路降维生成的 MemoryRef: {prompt}"
        info_id = match.group(1)
        hydrated = await self._memory.read_refs(session_id=context.session_id, artifact_ids=[info_id])
        assert "DEF_SOURCE_CODE_LINE_120_CRITICAL_LOGIC = True" in hydrated

        return AgentResponse(
            status=AgentStatus.COMPLETED,
            final_answer=f"已基于引用 {info_id} 完成修改与单测验证（exit_code=0）。",
            steps=[AgentStep(step_index=1, thought="水合原文并修改验证", action="edit_file")],
        )

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        yield await self.run(context, decision)


class _MockGovernorLLM:
    """模拟 Plan 统筹者大模型：Round 1 调用 think__plan_todos 拆解 2 步任务；Round 2 交卷"""

    def __init__(self, memory_pool: SessionVaultPool, session_id: str) -> None:
        self._round = 0
        self._pool = memory_pool
        self._sid = session_id

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_MockGovernorLLM":
        _ = kwargs
        tool_names = {t.name for t in tools}
        assert "think__plan_todos" in tool_names
        assert "memory__promote_to_wiki_candidate" not in tool_names
        assert "git__push" not in tool_names
        return self

    async def ainvoke(self, messages: Any, **kwargs: Any) -> AIMessage:
        _ = (messages, kwargs)
        self._round += 1
        if self._round == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_plan_1",
                        "name": "think__plan_todos",
                        "args": {
                            "current_goal": "探索核心模块并基于引用完成修复验证",
                            "cited_memory_ids": [],
                            "reasoning_trace": "先派发 code_explore 扫描源码，再由 file_modify 按引用修改。",
                            "todos": [
                                {
                                    "todo_id": "todo_explore",
                                    "depends_on": [],
                                    "capability_tag": "code_explore",
                                    "atomic_instruction": "扫描核心调度逻辑并提取关键边界",
                                    "input_memory_refs": [],
                                    "acceptance_criteria": "定位关键函数行号与逻辑",
                                },
                                {
                                    "todo_id": "todo_modify",
                                    "depends_on": ["todo_explore"],
                                    "capability_tag": "file_modify",
                                    "atomic_instruction": "根据前序探索引用修改代码并验证",
                                    "input_memory_refs": [],
                                    "acceptance_criteria": "代码修改落盘且单测通过",
                                },
                            ],
                            "final_answer_if_ready": None,
                        },
                    }
                ],
            )

        info_dir = self._pool._root / self._sid / "debug" / "information"
        saved_ids = [
            p.stem
            for p in info_dir.glob("info_*.md")
            if "plan_think" not in p.read_text(encoding="utf-8")
        ]
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_plan_2",
                    "name": "think__plan_todos",
                    "args": {
                        "current_goal": "所有原子步骤已完成并验证通过",
                        "cited_memory_ids": saved_ids,
                        "reasoning_trace": "全部 Todos 均已绿灯完成，输出最终汇总。",
                        "todos": [],
                        "final_answer_if_ready": "🎉 全部原子任务已通过事件驱动总线调度完成并验收通过！",
                    },
                }
            ],
        )
@pytest.mark.asyncio
async def test_event_driven_planning_and_memory_bus_smoke(tmp_path: Path) -> None:
    """
    全链路架构重构端到端冒烟测试：
    1. EventBusCatalog 自发现扫描 memory 总线订阅插件；
    2. AggregatedToolRegistry 按 'plan_governor' 角色装配 think__plan_todos + memory 工具；
    3. EventDrivenPlanOrchestrator 驱动 TodoProgressBoard 实时推送前端状态流（⏳ -> 🔄 -> ✅）；
    4. TaskDispatcher 对 >2000 chars 产物自动旁路直写轨道一并降维为 MemoryRef；
    5. 全局验收通过后发布 TaskVerifiedSuccessEvent，异步触发轨道二候选知识沉淀。
    """
    session_id = "sess_arch_smoke"
    runtime_root = tmp_path / "10_inbox" / "runtime_memory"
    global_root = tmp_path / "20_wiki"

    EventBusCatalog.discover(("components.internal_knowledge.memory",))
    event_bus = AsyncEventBus(max_payload_bytes=2048)

    pool = SessionVaultPool(runtime_root=runtime_root)
    global_storage = LocalMarkdownStorage(vault_root=global_root, top_k=5)
    mock_engine = MagicMock()
    mock_engine.storage = global_storage
    mock_engine.organization.organize = AsyncMock(side_effect=lambda env: env)

    runtime_memory = IsomorphicMemoryRouter(
        MemoryOpContext(pool=pool, global_storage=global_storage, global_engine=mock_engine)
    )
    event_bus.update_dependencies({"runtime_memory": runtime_memory})

    tool_registry = AggregatedToolRegistry.build_from_catalog(
        packages=("infra.tools",),
        allowed_roots=[tmp_path],
        runtime_memory=runtime_memory,
    )
    dummy_worker = _DummyAtomicWorker(memory_router=runtime_memory)
    agent_registry = AgentRegistry([dummy_worker])

    dispatcher = TaskDispatcher(
        resolver=agent_registry,
        event_bus=event_bus,
        runtime_memory=runtime_memory,
        capability_registry=CapabilityWorkerRegistry(),
        max_concurrency=2,
    )
    governor_llm = _MockGovernorLLM(memory_pool=pool, session_id=session_id)
    orchestrator = PlannerStrategyRegistry.create(
        "event_driven",
        llm_client=governor_llm,
        event_bus=event_bus,
        dispatcher=dispatcher,
        tool_registry=tool_registry,
        runtime_memory=runtime_memory,
        sop_explorer=SopContextExplorer(runtime_memory=runtime_memory),
        max_replans=2,
    )
    plan_agent = PlanAndSolveAgent(event_orchestrator=orchestrator)

    from infra.observability import legacy_context as _obs_legacy

    status_q: asyncio.Queue[Any] = asyncio.Queue()
    tokens = bind_observability_context(
        trace_id="tr_arch_smoke",
        session_id=session_id,
    )
    q_token = _obs_legacy._stream_queue_var.set(status_q)
    try:
        ctx = RouteContext(session_id=session_id, current_input="请分析并修复核心调度逻辑")
        dec = RouteDecision(
            target_node="plan_solve_agent",
            confidence=1.0,
        )

        resp = await plan_agent.run(ctx, dec)

        assert resp.status == AgentStatus.COMPLETED
        assert "全部原子任务已通过事件驱动总线调度完成" in resp.final_answer
        assert len(resp.metadata["golden_refs"]) >= 1

        emitted_texts: List[str] = []
        while not status_q.empty():
            item = status_q.get_nowait()
            emitted_texts.append(item["message"] if isinstance(item, dict) else str(item))
        joined_status = "\n".join(emitted_texts)
        assert "执行计划与实时进度" in joined_status
        assert "⏳ **[todo_explore]**" in joined_status
        assert "🔄 **[todo_explore]**" in joined_status
        assert "✅ **[todo_explore]**" in joined_status
        assert "✅ **[todo_modify]**" in joined_status
        assert "(v1 | 2/2)" in joined_status

        await asyncio.sleep(0.05)
        mock_engine.organization.organize.assert_awaited_once()
        promoted_files = list((global_root / "debug" / "information").glob("info_*.md"))
        assert len(promoted_files) >= 1, "验真通过的切片应已通过总线订阅插件异步沉淀至 20_wiki/debug/"
    finally:
        _obs_legacy._stream_queue_var.reset(q_token)
        reset_observability_context(tokens)

