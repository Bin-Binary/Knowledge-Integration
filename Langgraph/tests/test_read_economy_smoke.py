# tests/test_read_economy_smoke.py
"""第 2 批（F14/F15/F16/F18）定向单测：读缓存与落消息前截断、控熵遥测、DAG 宽度硬校验、细键种子。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest

from components.planning.strategies.dag_width import (
    WidthAction,
    compute_parallel_width,
    resolve_plan_width,
    serialize_overflow,
)
from config.execution_budget import ExecutionBudgetConfig
from infra.deepagent.middlewares.context_window import (
    CONTEXT_STATS_VAR,
    DeepAgentContextWindowMiddleware,
)
from infra.deepagent.middlewares.read_cache import (
    DeepAgentReadCacheMiddleware,
    READ_FILE_TRUNCATION_HINT,
)
from schemas.plan import ExecutionPlan, PlanStep

_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def _request(name: str, args: dict, call_id: str = "call_1") -> ToolCallRequest:
    return ToolCallRequest(tool_call={"name": name, "args": args, "id": call_id},
                           tool=None, state=None, runtime=None)


def _echo(content: str, name: str = "read_file"):
    async def handler(_req: ToolCallRequest) -> ToolMessage:
        return ToolMessage(content=content, tool_call_id="call_1", name=name)

    return handler


def _read(tmp_path: Path, name: str, body: str) -> Path:
    target = tmp_path / name
    target.write_text(body, encoding="utf-8")
    return target


def _cache(tmp_path: Path, **overrides) -> DeepAgentReadCacheMiddleware:
    return DeepAgentReadCacheMiddleware(
        worker_name="smoke", workspace_root=str(tmp_path), **overrides
    )


def test_read_cache_reuses_result_for_unchanged_file(tmp_path: Path) -> None:
    """同一文件未变更时二次读取命中缓存，处理器只被调用一次（读放大收敛）"""
    _read(tmp_path, "a.txt", "alpha")
    calls: list[int] = []

    async def handler(req: ToolCallRequest) -> ToolMessage:
        calls.append(1)
        return ToolMessage(content="alpha", tool_call_id="call_1", name="read_file")

    middleware = _cache(tmp_path)
    req = _request("read_file", {"file_path": "/a.txt", "offset": 0, "limit": 200})

    first = asyncio.run(middleware.awrap_tool_call(req, handler))
    second = asyncio.run(middleware.awrap_tool_call(req, handler))

    assert len(calls) == 1
    assert first.content == second.content == "alpha"


def test_read_cache_invalidates_on_file_change(tmp_path: Path) -> None:
    """文件指纹变化（size/mtime 改变）后缓存自动失效，返回最新内容"""
    _read(tmp_path, "b.txt", "short")
    calls: list[str] = []

    async def handler(req: ToolCallRequest) -> ToolMessage:
        body = (tmp_path / "b.txt").read_text(encoding="utf-8")
        calls.append(body)
        return ToolMessage(content=body, tool_call_id="call_1", name="read_file")

    middleware = _cache(tmp_path)
    req = _request("read_file", {"file_path": "/b.txt"})
    asyncio.run(middleware.awrap_tool_call(req, handler))

    _read(tmp_path, "b.txt", "much longer body than before")
    result = asyncio.run(middleware.awrap_tool_call(req, handler))

    assert len(calls) == 2
    assert result.content == "much longer body than before"


def test_read_cache_truncates_before_message_and_hints_next_offset(tmp_path: Path) -> None:
    """超限输出在落消息前截断，并给出可续读的 offset 提示（禁止先灌满再折叠）"""
    _read(tmp_path, "c.txt", "x")
    body = "\n".join(f"line-{i}" for i in range(400))
    middleware = _cache(tmp_path, max_read_file_chars=200)
    req = _request("read_file", {"file_path": "/c.txt", "offset": 0})

    result = asyncio.run(middleware.awrap_tool_call(req, _echo(body)))

    assert len(str(result.content)) < len(body)
    assert READ_FILE_TRUNCATION_HINT.split("{")[0] in str(result.content)
    assert "offset=" in str(result.content)


def test_read_cache_passes_through_non_read_tools(tmp_path: Path) -> None:
    """非只读工具不参与缓存与截断，原始结果原样返回"""
    middleware = _cache(tmp_path, max_read_file_chars=200)
    body = "z" * 500

    result = asyncio.run(
        middleware.awrap_tool_call(_request("write_file", {"file_path": "/d.txt"}), _echo(body))
    )

    assert result.content == body


def test_read_cache_disabled_by_config(tmp_path: Path) -> None:
    """缓存开关关闭时不缓存：重复调用每次都落到真实处理器"""
    _read(tmp_path, "e.txt", "echo")
    calls: list[int] = []

    async def handler(_req: ToolCallRequest) -> ToolMessage:
        calls.append(1)
        return ToolMessage(content="echo", tool_call_id="call_1", name="read_file")

    middleware = _cache(tmp_path, enable_cache=False)
    req = _request("read_file", {"file_path": "/e.txt"})
    asyncio.run(middleware.awrap_tool_call(req, handler))
    asyncio.run(middleware.awrap_tool_call(req, handler))
    assert len(calls) == 2


def test_context_window_records_fold_telemetry() -> None:
    """控熵遥测：超出字节阈值触发剪切时，峰值字节与折叠条数写入上下文变量"""
    middleware = DeepAgentContextWindowMiddleware(
        worker_name="smoke", keep_recent=1, tool_msg_threshold=100000, max_context_bytes=1024,
    )
    messages: list = [HumanMessage(content="目标")]
    for index in range(3):
        call_id = f"call_{index}"
        messages.append(AIMessage(content="", tool_calls=[
            {"name": "read_file", "args": {"file_path": "/x"}, "id": call_id}]))
        messages.append(ToolMessage(content="X" * 2000, tool_call_id=call_id, name="read_file"))

    token = CONTEXT_STATS_VAR.set([0, 0])
    try:
        middleware._govern_context(messages, current_round=1, max_rounds=8)
        stats = CONTEXT_STATS_VAR.get()
    finally:
        CONTEXT_STATS_VAR.reset(token)

    assert stats[0] >= 6000
    assert stats[1] >= 1


def _plan(*depths: list[int]) -> ExecutionPlan:
    steps: list = []
    prev: list[int] = []
    for ids in depths:
        steps.extend(PlanStep(step_id=i, description=f"step-{i}", assigned_node="worker",
                              depends_on=prev) for i in ids)
        prev = list(ids)
    return ExecutionPlan(goal="g", steps=steps)


def test_dag_width_computes_layer_concurrency() -> None:
    """并行宽度按深度层统计：两层各 2 步 => 宽度 2；纯线性链 => 宽度 1"""
    assert compute_parallel_width(_plan([1], [2, 3]).steps) == 2
    assert compute_parallel_width(_plan([1], [2], [3]).steps) == 1


def test_dag_width_rejects_overflow_when_turns_remain() -> None:
    """宽度超过并发上限且仍有轮次时打回重规划，不改写原计划"""
    plan = _plan([1], [2, 3, 4, 5, 6, 7])
    verdict = resolve_plan_width(plan, max_concurrency=3, can_reject=True)

    assert verdict.action is WidthAction.REJECT
    assert verdict.width == 6
    assert verdict.plan is plan


def test_dag_width_serializes_overflow_at_last_turn() -> None:
    """无剩余轮次时串行化兜底：宽度收敛到上限、步骤一条不丢"""
    plan = _plan([1], [2, 3, 4, 5, 6, 7])
    verdict = resolve_plan_width(plan, max_concurrency=3, can_reject=False)

    assert verdict.action is WidthAction.SERIALIZE
    assert len(verdict.plan.steps) == len(plan.steps)
    assert compute_parallel_width(serialize_overflow(plan.steps, 3)) == 3


def test_budget_policy_contains_fine_key_write_seed() -> None:
    """F18 细键种子：complex_plan/write|2-3 高复杂度必须给出 36 轮与读限流字段"""
    entries = json.loads((_CONFIG_DIR / "budget_policy.json").read_text(encoding="utf-8"))["entries"]
    fine = [e for e in entries if e["task_type"] == "complex_plan/write|2-3"]

    assert len(fine) == 1
    assert fine[0]["max_worker_rounds"] == 36
    assert fine[0]["max_read_file_chars"] >= 1000
    assert fine[0]["max_parallel_reads"] >= 1


def test_read_limits_flow_from_config_to_spec() -> None:
    """F17 载体：读限流三字段由 execution_budget 经 spec_overrides 原值透传给 DeepWorkerSpec"""
    from infra.deepagent.spec import DeepWorkerSpec

    raw = json.loads((_CONFIG_DIR / "agent_settings.json").read_text(encoding="utf-8"))
    budget = ExecutionBudgetConfig.model_validate(raw["execution_budget"])
    overrides = budget.worker.spec_overrides()
    spec = DeepWorkerSpec(worker_name="probe", system_prompt="p", **overrides)

    assert spec.max_read_file_chars == budget.worker.max_read_file_chars
    assert spec.max_parallel_reads == budget.worker.max_parallel_reads
    assert spec.enable_read_cache == budget.worker.enable_read_cache