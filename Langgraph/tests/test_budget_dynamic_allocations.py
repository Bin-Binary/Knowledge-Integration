# tests/test_budget_dynamic_allocations.py
"""动态资源袋预算核心定向单测：白名单净化、签名自发现注入、来源自动取键、规划期折叠与净化。"""
from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from components.planning.strategies.dag_planner import CyberneticDagPlanner
from config.budget_key_config import load_complexity_policy, load_task_type_catalog
from config.execution_budget import ExecutionBudgetConfig
from infra.budget import build_budget_resolver
from infra.budget.keys import budget_card_artifact_id
from infra.budget.resolution import (
    BudgetCard,
    BudgetKey,
    BudgetPayload,
    BudgetResolution,
    sanitize_allocations,
)
from infra.budget.sources.policy_seed import PolicySeedSource
from infra.budget.sources.wiki_card import WikiBudgetCardSource
from infra.deepagent.middlewares.compaction import sanitize_tool_call_pairs

_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

_EXPECTED_KEYS = {
    "max_probe_rounds", "max_probe_obs_chars", "max_concurrency", "max_worker_rounds",
    "max_step_relays", "max_replans", "max_recovery_attempts", "max_context_bytes",
    "max_read_file_chars", "max_parallel_reads",
    "tool_msg_threshold", "in_task_keep_recent", "keep_recent_turns", "memory_recall_top_k",
    "baseline_ttl_highly_compressed", "baseline_ttl_parametric_dynamic",
    "baseline_ttl_immune_or_static", "policy_gate_min_confidence",
    "policy_gate_min_sample_size", "router_min_confidence_threshold",
}


def _budget_config() -> ExecutionBudgetConfig:
    raw = json.loads((_CONFIG_DIR / "agent_settings.json").read_text(encoding="utf-8"))
    return ExecutionBudgetConfig.model_validate(raw["execution_budget"])


def _planner(**overrides) -> CyberneticDagPlanner:
    kwargs = dict(llm_client=object(), available_workers={"workspace_builder": "落盘"})
    kwargs.update(overrides)
    return CyberneticDagPlanner(**kwargs)


def test_default_allocations_covers_twenty_business_keys() -> None:
    """配置层兜底底座必须一次给全 20 项业务预算，且全部为合法数值"""
    allocations = _budget_config().default_allocations()

    assert set(allocations) == _EXPECTED_KEYS
    assert all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in allocations.values())
    assert allocations["max_step_relays"] == 3
    assert allocations["max_probe_rounds"] == 3
    assert allocations["max_read_file_chars"] == 6000
    assert allocations["max_parallel_reads"] == 4


def test_sanitize_allocations_strips_metadata_non_numeric_and_unknown() -> None:
    """净化函数：元数据键与非数值项一律剥离，白名单外键丢弃且不污染资源袋"""
    raw = {
        "max_rounds": 16, "max_context_bytes": 49152.0, "task_type": "complex_plan",
        "confidence": 0.9, "card_id": "x", "note": "文本", "flag": True,
        "rogue_key": 7,
    }
    bag = sanitize_allocations(raw, ["max_rounds", "max_context_bytes"], origin="unit")

    assert bag == {"max_rounds": 16, "max_context_bytes": 49152.0}


def test_resolution_bind_to_only_yields_declared_signature() -> None:
    """签名自发现注入：目标未声明的预算键被静默裁剪，声明过的原值注入"""
    resolution = BudgetResolution(
        {"max_context_bytes": 49152, "memory_recall_top_k": 5}, source="level_2"
    )

    def consumer(*, max_context_bytes: int, other: int = 1) -> None:
        return None

    assert resolution.bind_to(consumer) == {"max_context_bytes": 49152}
    assert resolution.value("memory_recall_top_k") == 5
    assert resolution.value("unknown_budget") is None


def test_payload_merge_keeps_previous_value_for_absent_keys() -> None:
    """逐层累加：新卡只覆盖自身携带的键，缺省键保留前层裁决值（legacy 轮次键就地提升）"""
    payload = BudgetPayload({"max_worker_rounds": 16, "max_replans": 3})
    merged = payload.merged(BudgetCard("card_a", allocations={"max_replans": 1}))

    assert merged.allocations == {"max_worker_rounds": 16, "max_replans": 1}


def test_payload_merge_promotes_legacy_rounds_key() -> None:
    """R6 单轨收敛：旧卡只写 max_rounds 时合并结果统一为业务键，杜绝双轨覆盖"""
    payload = BudgetPayload({"max_worker_rounds": 24, "max_replans": 3})
    merged = payload.merged(BudgetCard("card_legacy", allocations={"max_rounds": 16}))

    assert merged.allocations == {"max_worker_rounds": 16, "max_replans": 3}
    assert "max_rounds" not in merged.allocations


def test_wiki_card_source_auto_discovers_numeric_fields(tmp_path: Path) -> None:
    """wiki 卡来源：不再依赖固定字段清单，白名单内的任意数值键都自动进入资源袋"""
    artifact_id = budget_card_artifact_id("complex_plan", "high")
    card_dir = tmp_path / "gold" / "information"
    card_dir.mkdir(parents=True)
    (card_dir / f"{artifact_id}.md").write_text(
        "---\n"
        "max_rounds: 20\n"
        "max_context_bytes: 49152\n"
        "memory_recall_top_k: 8\n"
        "confidence: 0.9\n"
        "sample_size: 30\n"
        "policy_version: v2\n"
        "---\n正文 max_replans: 99 不应被采信\n",
        encoding="utf-8",
    )

    source = WikiBudgetCardSource(
        str(tmp_path), allowed_keys=["max_rounds", "max_context_bytes", "memory_recall_top_k"]
    )
    card = source.lookup(BudgetKey("complex_plan", "complex_plan", "high"))

    assert card is not None
    assert card.allocations == {
        "max_rounds": 20, "max_context_bytes": 49152, "memory_recall_top_k": 8
    }
    assert card.sample_size == 30
    assert card.policy_version == "v2"
    assert card.max_rounds == 20


def test_policy_seed_source_auto_discovers_numeric_fields(tmp_path: Path) -> None:
    """冷启动种子来源：条目内非元数据数值键全部进入资源袋，未知键由白名单丢弃"""
    seed_path = tmp_path / "budget_policy.json"
    seed_path.write_text(
        json.dumps(
            {
                "policy_version": "v1",
                "entries": [
                    {
                        "task_type": "complex_plan",
                        "complexity": "medium",
                        "max_rounds": 12,
                        "max_recovery_attempts": 2,
                        "rogue_budget": 9,
                        "card_id": "ignored",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    source = PolicySeedSource(str(seed_path), allowed_keys=["max_rounds", "max_recovery_attempts"])
    card = source.lookup(BudgetKey("complex_plan", "complex_plan", "medium"))

    assert card is not None
    assert card.allocations == {"max_rounds": 12, "max_recovery_attempts": 2}
    assert card.policy_version == "v1"


def test_resolver_applies_allowed_keys_from_config() -> None:
    """装配入口：白名单由配置兜底键自动派生，相位 1/相位 2 均只交付合法业务键"""
    config = _budget_config()
    resolver = build_budget_resolver(
        config,
        catalog=load_task_type_catalog(str(_CONFIG_DIR / "task_type_catalog.json")),
        complexity_policy=load_complexity_policy(str(_CONFIG_DIR / "complexity_policy.json")),
    )

    coarse = resolver.resolve_for_intent("complex_plan")

    class _Plan:
        steps: list = []
        declared_complexity = "high"

    fine = resolver.resolve_for_plan(intent="complex_plan", plan=_Plan())

    allowed = _EXPECTED_KEYS | {"max_rounds"}
    assert set(coarse.allocations) <= allowed
    assert set(fine.allocations) <= allowed
    assert fine.max_rounds >= 1
    assert fine.value("max_context_bytes", 0) >= 1024


def test_planner_apply_budget_tightens_probe_and_context() -> None:
    """相位 1 预算注入：探测轮次只收紧不放开，观测限流与上下文预算同步生效"""
    planner = _planner(max_probe_rounds=4, max_probe_obs_chars=3000, max_context_bytes=49152)
    planner.apply_budget(
        max_rounds=1, max_concurrency=2, max_probe_obs_chars=800, max_context_bytes=8192
    )

    assert planner._max_probe_rounds == 1
    assert planner._max_concurrency == 2
    assert planner._max_probe_obs_chars == 800
    assert planner._max_context_bytes == 8192

    planner.apply_budget(max_rounds=16, max_concurrency=8, max_probe_obs_chars=99999)
    assert planner._max_probe_rounds == 1
    assert planner._max_concurrency == 8


def test_planner_fold_keeps_tool_call_pairing() -> None:
    """原位折叠：旧观察被替换为摘要占位，但 tool_call_id 配对与最近观察保持不变"""
    planner = _planner(max_context_bytes=1024)
    messages: list = [HumanMessage(content="目标")]
    for index in range(4):
        call_id = f"call_{index}"
        messages.append(
            AIMessage(
                content="", tool_calls=[{"name": "skill__read_doc", "args": {}, "id": call_id}]
            )
        )
        messages.append(ToolMessage(content="X" * 1000, tool_call_id=call_id, name="skill__read_doc"))

    folded = planner._fold_probe_observations(messages)
    tools = [m for m in messages if isinstance(m, ToolMessage)]

    assert folded < 4000
    assert len(tools) == 4
    assert [m.tool_call_id for m in tools] == [f"call_{index}" for index in range(4)]
    assert str(tools[0].content).startswith("[已折叠的探针观察")
    assert tools[-1].content == "X" * 1000


def test_planner_sanitize_messages_drops_unanswered_tool_calls() -> None:
    """兜底净化：无应答的 tool_calls 连同孤立 ToolMessage 一并剔除，保证消息配对合法"""
    messages = [
        HumanMessage(content="目标"),
        AIMessage(content="", tool_calls=[{"name": "t", "args": {}, "id": "orphan"}]),
        AIMessage(content="", tool_calls=[{"name": "t", "args": {}, "id": "paired"}]),
        ToolMessage(content="ok", tool_call_id="paired", name="t"),
    ]

    sanitized = sanitize_tool_call_pairs(messages)

    assert [type(m) for m in sanitized] == [HumanMessage, AIMessage, ToolMessage]
    assert sanitized[1].tool_calls[0]["id"] == "paired"
    assert sanitized[2].tool_call_id == "paired"


def test_planner_probe_observation_respects_char_limit() -> None:
    """观测限流：单次探针观察按 max_probe_obs_chars 截断，避免单条观察爆炸"""
    planner = _planner(max_probe_obs_chars=500)

    class _Tool:
        name = "skill__read_doc"

        def invoke(self, args):
            return "Y" * 2000

    obs = asyncio.run(planner._invoke_probe_tool(_Tool(), "skill__read_doc", {}))

    assert len(obs) == 500

def test_dispatcher_worker_rounds_prefers_business_key() -> None:
    """下游对齐：max_worker_rounds 为唯一业务键，缺省时才回退 legacy max_rounds 与静态表"""
    from components.planning.dispatcher import DagTaskDispatcher

    dispatcher = DagTaskDispatcher(planner=object(), resolver=object())

    assert dispatcher._worker_rounds(BudgetResolution({"max_worker_rounds": 24})) == 24
    assert dispatcher._worker_rounds(BudgetResolution({"max_rounds": 9}, static_rounds=12)) == 9
    assert dispatcher._worker_rounds(BudgetResolution(static_rounds=12)) == 12


def test_router_threshold_injected_from_budget_config() -> None:
    """路由阈值单一来源：业务目录原值不被篡改，装配期注入 execution_budget 兜底默认值"""
    from types import SimpleNamespace

    from schemas import RouteCatalog

    module = importlib.import_module("app.assembly.stages.01_core_infra")
    catalog = RouteCatalog(min_confidence_threshold=0.55)
    ctx = SimpleNamespace(
        sys_cfg=SimpleNamespace(execution_budget=ExecutionBudgetConfig()),
        biz_cfg=SimpleNamespace(route_catalog=catalog),
    )

    injected = module._route_catalog(ctx)

    assert injected.min_confidence_threshold == ExecutionBudgetConfig().defaults.router_min_confidence_threshold
    assert catalog.min_confidence_threshold == 0.55