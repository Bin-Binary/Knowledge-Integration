# tests/test_budget_reflection_smoke.py
"""第 4 批冒烟（D5 / D11）：反思 agent 预算卡挖掘、三阶段治理与种子回编译。"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from langchain_core.language_models.fake_chat_models import FakeListChatModel

import pytest

from components.reflection import BudgetReflectionAgent, mine_budget_card, render_budget_card
from config.budget_key_config import load_task_type_catalog
from infra.budget import compile_policy
from infra.deepagent.middlewares.context_window import (
    ROUND_BOX_VAR,
    ROUND_BUDGET_VAR,
    DeepAgentContextWindowMiddleware,
)
from infra.event_bus import AsyncEventBus, EventBusCatalog
from infra.exceptions import ProcessCulminationRelaySignal
from infra.budget.keys import budget_card_artifact_id
from infra.budget.resolution import BudgetCard, BudgetKey
from infra.budget.sources.wiki_card import WikiBudgetCardSource, parse_budget_card
from schemas.planning_events import BudgetUsageTrace, TaskVerifiedSuccessEvent

CATALOG_PATH = Path(__file__).resolve().parent.parent / "config" / "task_type_catalog.json"


def _trace(**overrides) -> BudgetUsageTrace:
    payload = dict(
        task_type="complex_plan/dag_worker",
        intent="complex_plan",
        complexity="high",
        max_worker_rounds=24,
        max_step_relays=6,
        max_replans=2,
        max_concurrency=4,
        replans_used=1,
        relays_used=2,
        observed_max_step_relays=2,
        rounds_used=12,
        source="level_3",
    )
    payload.update(overrides)
    return BudgetUsageTrace(**payload)


def test_mine_budget_card_never_shrinks_below_current() -> None:
    """R6 不倒缩：候选轮次不得低于现行配额（24），接力按单步最大棒次 +1 收敛"""
    draft = mine_budget_card(_trace())

    assert draft is not None
    assert draft.artifact_id == budget_card_artifact_id("complex_plan/dag_worker", "high")
    assert draft.max_worker_rounds == 24
    assert draft.max_step_relays == 3
    assert draft.max_replans == 2
    assert draft.max_concurrency == 4
    assert draft.sample_size == 1
    assert draft.confidence == pytest.approx(0.57, abs=1e-6)


def test_mine_budget_card_adds_margin_when_ceiling_hit() -> None:
    """触顶：实际用量等于当前上限时必须追加余量，永不欠预算"""
    draft = mine_budget_card(_trace(rounds_used=24))

    assert draft is not None
    assert draft.max_worker_rounds == 29


def test_mine_budget_card_blends_with_history() -> None:
    """历史样本加权：新观测不直接改写卡面，而是按样本量平滑收敛"""
    existing = BudgetCard(card_id="budget_policy__x", max_worker_rounds=20, sample_size=4, policy_version="v1")
    draft = mine_budget_card(_trace(rounds_used=24), existing=existing)

    assert draft is not None
    assert draft.max_worker_rounds == round((20 * 4 + 29) / 5)
    assert draft.sample_size == 5
    assert draft.policy_version == "v1.5"


def test_mine_budget_card_keeps_fine_key_signature() -> None:
    """R4 不变量：细键仅归一化 intent 段，执行器签名段原样保留，解析侧可达"""
    task_type = "complex_plan/write|2-3"
    draft = mine_budget_card(_trace(task_type=task_type))

    assert draft is not None
    assert draft.artifact_id == budget_card_artifact_id(task_type, "high")
    assert f"task_type: {task_type}" in render_budget_card(draft, session_id="s1", source="level_3")


def test_mine_budget_card_skips_unregistered_or_empty_task_type() -> None:
    assert mine_budget_card(_trace(task_type="")) is None


@pytest.mark.asyncio
async def test_reflection_agent_writes_debug_and_is_readable(tmp_path: Path) -> None:
    """反思产物只落 debug 区，且与 level_0 解析入口完全同构（写入即可回读）"""
    catalog = load_task_type_catalog(CATALOG_PATH)
    agent = BudgetReflectionAgent(vault_root=str(tmp_path), catalog=catalog)

    artifact_id = await agent.reflect(_trace(), session_id="smoke_session")
    assert artifact_id == budget_card_artifact_id("complex_plan/dag_worker", "high")

    written = tmp_path / "debug" / "information" / f"{artifact_id}.md"
    assert written.is_file()
    fields = parse_budget_card(written.read_text(encoding="utf-8"))
    assert fields["max_worker_rounds"] == "24"

    source = WikiBudgetCardSource(str(tmp_path))
    card = source.lookup(BudgetKey(task_type="complex_plan/dag_worker", intent="complex_plan", complexity="high"))
    assert card is not None
    assert card.max_worker_rounds == 24


@pytest.mark.asyncio
async def test_reflection_agent_cannot_write_protected_stages(tmp_path: Path) -> None:
    """三阶段治理：gold / release 强制只读，反思侧越权写入必须被拒绝"""
    catalog = load_task_type_catalog(CATALOG_PATH)
    agent = BudgetReflectionAgent(vault_root=str(tmp_path), catalog=catalog, write_stage="gold")

    assert await agent.reflect(_trace(), session_id="smoke_session") is None
    assert not (tmp_path / "gold" / "information").exists()


@pytest.mark.asyncio
async def test_reflection_agent_skips_unregistered_task_type(tmp_path: Path) -> None:
    catalog = load_task_type_catalog(CATALOG_PATH)
    agent = BudgetReflectionAgent(vault_root=str(tmp_path), catalog=catalog)

    assert await agent.reflect(_trace(task_type="unknown_domain/worker")) is None


def test_render_budget_card_frontmatter_is_parseable() -> None:
    """渲染后的 front-matter 必须能被解析器原样取回（写入/读取契约同构）"""
    draft = mine_budget_card(_trace())
    assert draft is not None

    text = render_budget_card(draft, session_id="s1", source="level_3")
    fields = parse_budget_card(text)
    assert fields["artifact_id"] == draft.artifact_id
    assert fields["max_worker_rounds"] == str(draft.max_worker_rounds)
    assert "max_rounds" not in fields
    assert fields["sample_size"] == str(draft.sample_size)


def test_policy_compiler_only_promotes_gated_cards(tmp_path: Path) -> None:
    """D11 回编译：只有过门禁（confidence>=0.7 且 sample_size>=20）的卡才进入种子"""
    def _write(stage: str, sample_size: int, confidence: str) -> None:
        target = tmp_path / stage / "information"
        target.mkdir(parents=True, exist_ok=True)
        artifact_id = budget_card_artifact_id("complex_plan", "high")
        (target / f"{artifact_id}.md").write_text(
            "---\n"
            f"max_worker_rounds: 48\nmax_step_relays: 6\nmax_replans: 3\nmax_concurrency: 6\n"
            f"confidence: {confidence}\nsample_size: {sample_size}\npolicy_version: v2\n"
            "---\n\n# card\n",
            encoding="utf-8",
        )

    _write("debug", 5, "0.60")
    _write("gold", 25, "0.85")

    payload = compile_policy(tmp_path, ["complex_plan", "chitchat"])
    assert payload["policy_version"] == "v1"
    assert len(payload["entries"]) == 1
    entry = payload["entries"][0]
    assert entry["task_type"] == "complex_plan"
    assert entry["source_stage"] == "gold"
    assert entry["max_worker_rounds"] == 48
    assert entry["sample_size"] == 25


@pytest.mark.asyncio
async def test_dispatcher_budget_trace_snapshot() -> None:
    """调度中枢打包的预算快照可直接被反思 agent 消费（字段一一对齐）"""
    from components.planning.dispatcher import DagTaskDispatcher
    from infra.budget.resolution import BudgetResolution

    dispatcher = DagTaskDispatcher(planner=object(), resolver=object())
    resolution = BudgetResolution(
        max_rounds=24,
        max_step_relays=6,
        max_replans=2,
        max_concurrency=4,
        source="level_2",
        task_type="complex_plan",
        intent="complex_plan",
        effective_complexity="high",
        card_id="policy_seed__complex_plan__high",
        policy_version="v1",
    )

    trace = dispatcher._budget_trace(resolution, replan_count=2)
    assert trace is not None
    assert trace.replans_used == 2
    assert trace.task_type == "complex_plan"
    assert trace.source == "level_2"
    assert trace.rounds_used is None

    draft = mine_budget_card(trace)
    assert draft is not None
    assert draft.max_worker_rounds == 24

@pytest.mark.asyncio
async def test_event_bus_drives_reflection_end_to_end(tmp_path: Path) -> None:
    """订阅自发现 + 参数自适应注入：验真事件发布后无需装配层显式调用即可落盘候选卡"""
    catalog = load_task_type_catalog(CATALOG_PATH)
    agent = BudgetReflectionAgent(vault_root=str(tmp_path), catalog=catalog)
    EventBusCatalog.discover(("components.reflection",))

    bus = AsyncEventBus(shared_deps={"budget_reflection_agent": agent})
    handled = await bus.publish(
        TaskVerifiedSuccessEvent(
            session_id="smoke_session",
            plan_version=1,
            task_summary="smoke",
            golden_info_ids=["info_demo"],
            budget_usage=_trace(),
        )
    )
    assert handled == 1

    artifact_id = budget_card_artifact_id("complex_plan/dag_worker", "high")
    assert (tmp_path / "debug" / "information" / f"{artifact_id}.md").is_file()

@pytest.mark.asyncio
async def test_context_window_honors_dynamic_round_budget() -> None:
    """D14 相位 2：运行期预算优先于构造期静态档位，且不改动中间件实例属性"""
    middleware = DeepAgentContextWindowMiddleware(worker_name="smoke_worker", max_rounds=24)
    request = MagicMock()
    request.messages = []
    request.tools = []
    request.override = MagicMock(return_value=request)

    async def _handler(req):  # noqa: ANN001
        return MagicMock(messages=[])

    token = ROUND_BUDGET_VAR.set(1)
    box_token = ROUND_BOX_VAR.set([0])
    try:
        with pytest.raises(ProcessCulminationRelaySignal):
            await middleware.awrap_model_call(request, _handler)
    finally:
        ROUND_BOX_VAR.reset(box_token)
        ROUND_BUDGET_VAR.reset(token)

    assert middleware._max_rounds == 24
    await middleware.awrap_model_call(request, _handler)


def test_runner_and_adapter_apply_budget_delegation() -> None:
    """预算能力协议：Runner 记录覆盖值，池适配器透传，未传值时保持静态档位"""
    from components.agents.generic_workers import GenericPoolWorkerAdapter
    from infra.deepagent.runner import DeepAgentWorkerRunner
    from infra.deepagent.spec import DeepWorkerSpec

    runner = DeepAgentWorkerRunner(DeepWorkerSpec(worker_name="smoke_worker", system_prompt="smoke"), llm_client=FakeListChatModel(responses=["ok"]))
    runner.apply_budget(max_rounds=12)
    assert runner._budget_max_rounds == 12
    runner.apply_budget(max_rounds=0)
    assert runner._budget_max_rounds == 1

    entry = MagicMock()
    entry.spec.worker_name = "smoke_worker"
    entry.runner = runner
    GenericPoolWorkerAdapter(pool=MagicMock(), entry=entry).apply_budget(max_rounds=9)
    assert runner._budget_max_rounds == 9


def test_dispatcher_applies_phase_two_budget_to_aware_worker() -> None:
    """相位 2 解析结果只注入声明了预算协议的执行器，普通执行器静默跳过"""
    from protocols import BudgetAwareWorkerProtocol

    class _Aware:
        agent_id = "aware_worker"

        def __init__(self) -> None:
            self.applied: list[int] = []

        def apply_budget(self, *, max_rounds=None) -> None:
            self.applied.append(max_rounds)

    aware = _Aware()
    assert isinstance(aware, BudgetAwareWorkerProtocol)

    from components.planning.dispatcher import DagTaskDispatcher
    from infra.budget.resolution import BudgetResolution

    dispatcher = DagTaskDispatcher(planner=object(), resolver=object())
    dispatcher._active_budget = BudgetResolution(
        max_rounds=18,
        max_step_relays=4,
        max_replans=2,
        max_concurrency=3,
        source="level_1",
        task_type="complex_plan",
        intent="complex_plan",
        effective_complexity="medium",
    )
    dispatcher._apply_worker_budget(aware)
    assert aware.applied == [18]

    plain = object()
    assert not isinstance(plain, BudgetAwareWorkerProtocol)
    dispatcher._apply_worker_budget(plain)