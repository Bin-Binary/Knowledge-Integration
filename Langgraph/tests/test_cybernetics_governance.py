# tests/test_cybernetics_governance.py
"""控制论闭环全链路治理的自动化验证：配置传播、消息降维、时效墙与中间件控熵。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from langchain.agents.middleware import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from components.planning.prompts import (
    build_dag_planner_system_prompt,
    build_replan_user_prompt,
)
from components.planning.relay_handler import StepRelayGovernor
from config.execution_budget import ExecutionBudgetConfig
from infra.cybernetics.activity import BaseGovernorActivity
from infra.cybernetics.models import CognitiveProcessSnapshot, ReducedEventSnapshot
from infra.cybernetics.protocol import ControlRiskProfile
from infra.deepagent.middlewares.compaction import (
    BASELINE_SNAPSHOT_PREFIX,
    compact_ai_tool_calls,
    compact_tool_messages,
    estimate_message_bytes,
    partition_messages_safely,
)
from infra.deepagent.middlewares.context_window import (
    LAST_EVENT_VAR,
    DeepAgentContextWindowMiddleware,
)
from infra.deepagent.spec import DeepWorkerSpec
from schemas.plan import PlanRiskProfile

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _build_tool_pair(
    idx: int,
    *,
    tool_name: str = "read_file",
    args: dict | None = None,
    output: str = "ok",
) -> list[BaseMessage]:
    call_id = f"tc{idx}"
    ai = AIMessage(
        content="",
        tool_calls=[
            {
                "name": tool_name,
                "args": args if args is not None else {"path": f"file_{idx}.py"},
                "id": call_id,
            }
        ],
    )
    return [ai, ToolMessage(content=output, tool_call_id=call_id, name=tool_name)]


def test_config_spec_overrides_propagation() -> None:
    """配置层字段必须按同名键无损透传进 DeepWorkerSpec"""
    raw = json.loads(
        (_PROJECT_ROOT / "config" / "agent_settings.json").read_text(encoding="utf-8")
    )
    budget = ExecutionBudgetConfig.model_validate(raw["execution_budget"])

    assert budget.worker.max_context_bytes == 32768
    assert budget.worker.baseline_ttl_seconds == {
        "HIGHLY_COMPRESSED": 300,
        "PARAMETRIC_DYNAMIC": 1800,
        "IMMUNE_OR_STATIC": 86400,
    }

    overrides = budget.worker.spec_overrides()
    spec_fields = set(DeepWorkerSpec.model_fields)
    for key in overrides:
        assert key in spec_fields, f"spec_overrides 输出键 {key} 不在 DeepWorkerSpec 字段中"

    spec = DeepWorkerSpec(worker_name="probe", system_prompt="probe", **overrides)
    assert spec.max_context_bytes == budget.worker.max_context_bytes
    assert spec.baseline_ttl_seconds == dict(budget.worker.baseline_ttl_seconds)


def test_partition_messages_preserves_tool_call_pairs() -> None:
    """切点落在 ToolMessage 上时必须自动回溯，绝不产生孤立工具消息"""
    msgs: list[BaseMessage] = [HumanMessage(content="goal")]
    msgs.extend(_build_tool_pair(1))
    msgs.extend(_build_tool_pair(2))

    head, middle, tail = partition_messages_safely(msgs, keep_recent=1)

    assert head == [msgs[0]]
    assert tail[-1] is msgs[-1]
    assert isinstance(tail[0], AIMessage), "tail 首条必须回溯到 AIMessage(tc2)"
    assert tail[0].tool_calls[0]["id"] == "tc2"
    for pos, msg in enumerate(tail):
        if isinstance(msg, ToolMessage):
            assert isinstance(tail[pos - 1], AIMessage), "tail 中出现无前置 AIMessage 的孤立 ToolMessage"
    assert not any(isinstance(m, ToolMessage) for m in [tail[0]])


def test_compact_ai_tool_calls_folds_large_write_file() -> None:
    """10KB 的 write_file content 必须被折叠，且 path 短字段完整保留"""
    big_payload = "x" * 10240
    msgs: list[BaseMessage] = [
        HumanMessage(content="goal"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "write_file",
                    "args": {"path": "src/main.py", "content": big_payload},
                    "id": "tc_write",
                }
            ],
        ),
        ToolMessage(content="written", tool_call_id="tc_write", name="write_file"),
    ]
    msgs.extend(_build_tool_pair(2))

    write_ai = msgs[1]
    assert isinstance(write_ai, AIMessage)
    before_bytes = estimate_message_bytes(write_ai)

    compacted = compact_tool_messages(msgs, keep_recent=2, tool_msg_threshold=500)
    folded_ai = compacted[1]
    assert isinstance(folded_ai, AIMessage)

    after_bytes = estimate_message_bytes(folded_ai)
    assert after_bytes < before_bytes * 0.5, "折叠后字节数应显著下降"

    args = folded_ai.tool_calls[0]["args"]
    assert args["path"] == "src/main.py", "path 短字段必须完整保留"
    assert "[历史参数已折叠" in args["content"]

    direct = compact_ai_tool_calls(write_ai, threshold=500)
    assert estimate_message_bytes(direct) < before_bytes


def test_governor_cross_enum_ttl_compatibility() -> None:
    """PlanRiskProfile 与 ControlRiskProfile 均按 `.name` 解析同一时效墙"""
    governor = BaseGovernorActivity(
        ttl_by_risk={
            "HIGHLY_COMPRESSED": 300,
            "PARAMETRIC_DYNAMIC": 1800,
            "IMMUNE_OR_STATIC": 86400,
        }
    )

    for profile in (
        PlanRiskProfile.HIGHLY_COMPRESSED,
        ControlRiskProfile.HIGHLY_COMPRESSED,
    ):
        process = CognitiveProcessSnapshot(
            worker_name=f"probe-{type(profile).__name__}",
            summary_payload={"key_findings": ["k1"]},
            control_risk_profile=profile,
        )
        event = governor.strip_dimension(process)
        assert event.imprint_legacy["_risk_profile"] == "HIGHLY_COMPRESSED"

        fresh = governor.reinject_baseline(
            event, now=event.terminal_node_culmination + 299
        )
        assert fresh is not None, "未超时基线必须可重注入"
        assert fresh["key_findings"] == ["k1"]

        expired = governor.reinject_baseline(
            event, now=event.terminal_node_culmination + 301
        )
        assert expired is None, "超出 300s 时效墙必须返回 None"

    stale = governor.strip_dimension(
        CognitiveProcessSnapshot(
            worker_name="static-probe",
            control_risk_profile=ControlRiskProfile.IMMUNE_OR_STATIC,
        )
    )
    assert (
        governor.reinject_baseline(
            stale, now=stale.terminal_node_culmination + 3600
        )
        is not None
    ), "IMMUNE_OR_STATIC 档位应按 86400s 放行"


def _build_oversized_history(
    *,
    start_idx: int,
    pairs: int,
    payload_chars: int,
) -> list[BaseMessage]:
    msgs: list[BaseMessage] = []
    for offset in range(pairs):
        msgs.extend(
            _build_tool_pair(
                start_idx + offset,
                output="y" * payload_chars,
            )
        )
    return msgs


def test_middleware_precall_compaction_and_dedup_baseline() -> None:
    """超阈值上下文必须被压回阈值内，且基线快照至多保留 1 条"""
    middleware = DeepAgentContextWindowMiddleware(
        worker_name="probe_worker",
        keep_recent=12,
        tool_msg_threshold=100000,
        enable_nudge=False,
        max_rounds=1000,
        max_context_bytes=8192,
    )

    tail_small: list[BaseMessage] = [HumanMessage(content=f"tail-{i}") for i in range(12)]

    first_batch: list[BaseMessage] = [HumanMessage(content="goal")]
    first_batch.extend(_build_oversized_history(start_idx=1, pairs=20, payload_chars=1000))
    first_batch.extend(tail_small)

    captured: list[list[BaseMessage]] = []

    async def handler(request: ModelRequest) -> ModelResponse:
        captured.append(list(request.messages))
        return ModelResponse(result=[AIMessage(content="done")])

    async def run_once(messages: list[BaseMessage]) -> tuple[list[BaseMessage], object]:
        request = ModelRequest(model=object(), messages=messages)
        await middleware.awrap_model_call(request, handler)
        return captured[-1], LAST_EVENT_VAR.get()

    out_first, event_first = asyncio.run(run_once(first_batch))

    limit_bytes = int(8192 * 1.5)
    assert sum(estimate_message_bytes(m) for m in out_first) <= limit_bytes, (
        "首轮超阈值上下文必须被压回相位阈值内"
    )
    baseline_count = sum(
        1
        for m in out_first
        if isinstance(m, HumanMessage)
        and str(m.content).startswith(BASELINE_SNAPSHOT_PREFIX)
    )
    assert baseline_count == 1

    second_batch = list(out_first)
    second_batch.extend(_build_oversized_history(start_idx=100, pairs=20, payload_chars=1000))
    second_batch.extend(tail_small)

    out_second, event_second = asyncio.run(run_once(second_batch))
    assert sum(estimate_message_bytes(m) for m in out_second) <= limit_bytes
    baseline_second = [
        m
        for m in out_second
        if isinstance(m, HumanMessage)
        and str(m.content).startswith(BASELINE_SNAPSHOT_PREFIX)
    ]
    assert len(baseline_second) <= 1, "历史旧基线快照必须被去重，禁止重复堆积"

    assert isinstance(event_first, ReducedEventSnapshot)
    assert isinstance(event_second, ReducedEventSnapshot)


def test_relay_governor_expired_imprint_forces_reverification() -> None:
    """过期印记必须注入强警告，有效印记则注入已核验文件清单"""
    governor = StepRelayGovernor(
        max_step_relays=8,
        ttl_by_risk={"HIGHLY_COMPRESSED": 300},
    )

    from infra.exceptions import ProcessCulminationRelaySignal
    from schemas import RouteContext

    class _Signal(ProcessCulminationRelaySignal):
        pass

    def _make_signal(culminated_at: float) -> ProcessCulminationRelaySignal:
        return ProcessCulminationRelaySignal(
            branch_name="probe_worker",
            trigger="TEMPORAL_TIMEOUT",
            culminated_at=culminated_at,
            imprint_legacy={
                "verified_files": ["a.py", "b.py"],
                "remaining_todos": ["finish c.py"],
            },
            risk_profile="HIGHLY_COMPRESSED",
        )

    base_ctx = RouteContext(session_id="s1", current_input="goal")
    import time as _time

    fresh_ctx = governor.prepare_next_relay(
        base_step_ctx=base_ctx,
        base_session_id="s1",
        plan_version=1,
        step_id=1,
        relay_count=1,
        relay_sig=_make_signal(_time.time()),
        relay_history=[],
    )
    assert "a.py" in fresh_ctx.current_input
    assert "finish c.py" in fresh_ctx.current_input
    assert fresh_ctx.session_id != base_ctx.session_id

    expired_ctx = governor.prepare_next_relay(
        base_step_ctx=base_ctx,
        base_session_id="s1",
        plan_version=1,
        step_id=1,
        relay_count=2,
        relay_sig=_make_signal(_time.time() - 600),
        relay_history=[],
    )
    assert "[印记时效已过期，禁止采信旧记忆，必须重新核验工作区实际文件]" in expired_ctx.current_input


def test_planning_prompts_pure_templates() -> None:
    """规划提示词已抽离为纯函数模板，且保持关键铁律段落"""
    system_prompt = build_dag_planner_system_prompt(
        structured_output={"type": "object"},
        workers={"repo_explorer": "只读调研"},
        skills={"skill-a": "规程 A"},
        tool_names=["skill__read_doc"],
        max_probe_rounds=3,
        max_concurrency=4,
    )
    assert "DAG Planner" in system_prompt
    assert "skill__read_doc" in system_prompt
    assert "高并发水平拆解" in system_prompt

    user_prompt = build_replan_user_prompt(
        goal="build kb",
        completed_lines=["- step1: ok"],
        error_reason="timeout",
        rag_context="ref",
    )
    assert "build kb" in user_prompt
    assert "timeout" in user_prompt
    assert "ref" in user_prompt