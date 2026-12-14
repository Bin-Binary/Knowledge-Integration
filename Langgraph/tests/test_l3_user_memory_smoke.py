# tests/test_l3_user_memory_smoke.py
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import List

import pytest

from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    MemoryOperationRegistry,
    SessionVaultPool,
    UserFoldReport,
    UserMemoryStore,
    get_user_memory_store,
)
from config.execution_budget import L3MemoryConfig
from infra.maintenance import GcScheduler
from infra.observability import (
    bind_observability_context,
    get_current_tenant_id,
    get_current_user_id,
    reset_observability_context,
)
from infra.tools.registry import AggregatedToolRegistry


@pytest.fixture()
def store(tmp_path: Path) -> UserMemoryStore:
    return UserMemoryStore(root=tmp_path / "user_memory", salt="unit-test-salt", retention_days=180)


@pytest.fixture()
def router(store: UserMemoryStore, tmp_path: Path) -> IsomorphicMemoryRouter:
    return IsomorphicMemoryRouter(
        MemoryOpContext(pool=SessionVaultPool(runtime_root=tmp_path / "runtime_memory"), user_store=store)
    )


def test_config_defaults_and_root_resolution() -> None:
    cfg = L3MemoryConfig()
    assert cfg.enabled is True
    assert cfg.retention_days == 180
    assert cfg.fold_cron == "03:00"
    assert Path(cfg.resolved_root()).is_absolute()
    with pytest.raises(Exception):
        L3MemoryConfig(fold_cron="3:00")
    with pytest.raises(Exception):
        L3MemoryConfig(retention_days=0)


def test_composite_identity_key_has_no_pii(store: UserMemoryStore) -> None:
    key = store.user_key("tenant_a", "alice@example.com")
    assert len(key) == 16 and all(c in "0123456789abcdef" for c in key)
    assert key == store.user_key("tenant_a", "alice@example.com")
    assert key != store.user_key("tenant_b", "alice@example.com")
    assert key != store.user_key("tenant_a", "bob@example.com")

    user_dir = store.user_dir("tenant_a", "alice@example.com")
    assert user_dir.name == key
    assert "alice" not in str(user_dir) and "example.com" not in str(user_dir)

    for bad in ("", "   "):
        with pytest.raises(ValueError):
            store.user_key(bad, "u1")
        with pytest.raises(ValueError):
            store.user_key("t1", bad)


def test_event_append_is_idempotent(store: UserMemoryStore) -> None:
    event_id, written = store.append_fact(
        tenant_id="tenant_a", user_id="u1", fact="用户偏好中文回答", fact_key="lang"
    )
    assert written is True
    assert event_id.startswith("evt_")

    same_id, written_again = store.append_fact(
        tenant_id="tenant_a", user_id="u1", fact="用户偏好中文回答", fact_key="lang"
    )
    assert same_id == event_id
    assert written_again is False
    assert len(store.load_events("tenant_a", "u1")) == 1

    month = time.strftime("%Y-%m")
    event_file = store.user_dir("tenant_a", "u1") / "events" / f"{month}.jsonl"
    assert event_file.is_file()
    record = json.loads(event_file.read_text(encoding="utf-8").splitlines()[0])
    assert record["schema_version"] == "v1"
    assert record["user_key"] == store.user_key("tenant_a", "u1")
    assert record["fact_key"] == "lang"

    index = json.loads((store.tenant_dir("tenant_a") / "_index.json").read_text(encoding="utf-8"))
    assert index["users"][store.user_key("tenant_a", "u1")]["user_id"] == "u1"


def test_fold_keeps_latest_fact_per_key(store: UserMemoryStore) -> None:
    store.append_fact(tenant_id="t", user_id="u", fact="偏好英文", fact_key="lang")
    store.append_fact(tenant_id="t", user_id="u", fact="偏好中文", fact_key="lang")
    store.append_fact(tenant_id="t", user_id="u", fact="在维护 Langgraph 项目", fact_key="project")

    profile = store.fold("t", "u")
    assert profile["event_count"] == 3
    assert profile["fact_count"] == 2
    assert profile["facts"]["lang"]["fact"] == "偏好中文"
    assert profile["facts"]["project"]["fact"] == "在维护 Langgraph 项目"
    assert (store.user_dir("t", "u") / "profile.json").is_file()

    reloaded = store.load_profile("t", "u")
    assert reloaded["fact_count"] == 2
    assert reloaded["schema_version"] == "v1"
    assert store.load_profile("t", "nobody") == {}


def test_retention_archive_excludes_expired_events(tmp_path: Path) -> None:
    clock = [time.time() - 400 * 86400]
    store = UserMemoryStore(
        root=tmp_path / "user_memory",
        salt="s",
        retention_days=30,
        now_fn=lambda: clock[0],
    )
    store.append_fact(tenant_id="t", user_id="u", fact="旧事实", fact_key="old")
    old_month = time.strftime("%Y-%m", time.localtime(clock[0]))
    assert (store.user_dir("t", "u") / "events" / f"{old_month}.jsonl").is_file()

    clock[0] = time.time()
    store.append_fact(tenant_id="t", user_id="u", fact="新事实", fact_key="new")
    profile = store.fold("t", "u")

    assert profile["archived_events"] == 1
    assert profile["fact_count"] == 1
    assert "old" not in profile["facts"] and "new" in profile["facts"]
    archive_file = store.user_dir("t", "u") / "archive" / f"{old_month}.jsonl"
    assert archive_file.is_file()
    assert len(store.load_events("t", "u", include_archived=True)) == 2


def test_corrupt_event_line_is_skipped(tmp_path: Path) -> None:
    store = UserMemoryStore(root=tmp_path / "user_memory", salt="s")
    store.append_fact(tenant_id="t", user_id="u", fact="有效事实", fact_key="k")
    event_file = next((store.user_dir("t", "u") / "events").glob("*.jsonl"))
    event_file.write_text(
        event_file.read_text(encoding="utf-8") + "{not-json\n", encoding="utf-8"
    )
    assert len(store.load_events("t", "u")) == 1
    assert store.fold("t", "u")["fact_count"] == 1


def test_profile_view_reads_snapshot_and_folds_on_demand(store: UserMemoryStore) -> None:
    store.append_fact(tenant_id="t", user_id="u", fact="偏好中文", fact_key="lang")
    assert store.profile_view("t", "u") == {"lang": "偏好中文"}
    assert (store.user_dir("t", "u") / "profile.json").is_file()

    store.append_fact(tenant_id="t", user_id="u", fact="偏好英文", fact_key="lang")
    assert store.profile_view("t", "u") == {"lang": "偏好中文"}
    assert store.profile_view("t", "nobody") == {}


def test_fold_all_reports_every_user(store: UserMemoryStore) -> None:
    store.append_fact(tenant_id="t1", user_id="u1", fact="f1", fact_key="k1")
    store.append_fact(tenant_id="t1", user_id="u2", fact="f2", fact_key="k2")
    store.append_fact(tenant_id="t2", user_id="u3", fact="f3", fact_key="k3")

    report = store.fold_all()
    assert isinstance(report, UserFoldReport)
    assert report.users_scanned == 3
    assert report.users_folded == 3
    assert report.users_skipped == 0
    assert store.run().users_scanned == 3

    index_path = store.tenant_dir("t1") / "_index.json"
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    payload["users"]["orphan_key"] = {"tenant_id": "t1"}
    index_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    skipped = store.fold_all()
    assert skipped.users_skipped == 1


@pytest.mark.asyncio
async def test_router_ops_store_and_read(router: IsomorphicMemoryRouter, store: UserMemoryStore) -> None:
    assert "store_user_fact" in MemoryOperationRegistry._HANDLERS
    assert "read_user_profile" in MemoryOperationRegistry._HANDLERS

    first = await router.store_user_fact(tenant_id="t", user_id="u", fact="偏好简洁输出", fact_key="style")
    assert "[L3_STORED]" in first
    assert store.user_key("t", "u") in first

    second = await router.store_user_fact(tenant_id="t", user_id="u", fact="偏好简洁输出", fact_key="style")
    assert "[L3_IDEMPOTENT]" in second

    profile_text = await router.read_user_profile(tenant_id="t", user_id="u")
    assert "[L3_PROFILE]" in profile_text
    assert "style: 偏好简洁输出" in profile_text


@pytest.mark.asyncio
async def test_router_degrades_without_user_store(tmp_path: Path) -> None:
    bare = IsomorphicMemoryRouter(MemoryOpContext(pool=SessionVaultPool(runtime_root=tmp_path / "rm")))
    assert "[L3_DISABLED]" in await bare.store_user_fact(tenant_id="t", user_id="u", fact="x")
    assert "[L3_DISABLED]" in await bare.read_user_profile(tenant_id="t", user_id="u")


@pytest.mark.asyncio
async def test_tool_provider_requires_bound_user_id(
    router: IsomorphicMemoryRouter, store: UserMemoryStore, tmp_path: Path
) -> None:
    registry = AggregatedToolRegistry.build_from_catalog(
        packages=("infra.tools",),
        allowed_roots=[tmp_path],
        runtime_memory=router,
    )
    tools = await registry.get_tools_for_agent("local_sandbox_agent")
    tool_map = {t.name: t for t in tools}
    assert "memory__store_user_fact" in tool_map

    tokens = bind_observability_context(trace_id="tr_l3", session_id="sess_l3")
    try:
        assert get_current_user_id() is None
        blocked = await tool_map["memory__store_user_fact"].ainvoke({"fact": "未绑定用户的事实"})
        assert "[L3_DISABLED]" in blocked
        assert store.load_events("default", "any") == []
    finally:
        reset_observability_context(tokens)

    tokens = bind_observability_context(
        trace_id="tr_l3", session_id="sess_l3", tenant_id="tenant_x", user_id="user_x"
    )
    try:
        assert get_current_tenant_id() == "tenant_x"
        assert get_current_user_id() == "user_x"
        receipt = await tool_map["memory__store_user_fact"].ainvoke(
            {"fact": "用户偏好深色主题", "fact_key": "theme"}
        )
        assert "[L3_STORED]" in receipt
        assert len(store.load_events("tenant_x", "user_x")) == 1
        assert "theme" in (store.fold("tenant_x", "user_x")["facts"])
    finally:
        reset_observability_context(tokens)


def test_scheduler_accepts_l3_store(store: UserMemoryStore) -> None:
    scheduler = GcScheduler(store, "03:00", name="l3-profile-fold")
    now = __import__("datetime").datetime(2026, 1, 1, 4, 0, 0)
    assert scheduler.next_run_at(now).isoformat().startswith("2026-01-02T03:00:00")
    now = __import__("datetime").datetime(2026, 1, 1, 1, 0, 0)
    assert scheduler.next_run_at(now).isoformat().startswith("2026-01-01T03:00:00")


def test_process_shared_store_is_singleton(tmp_path: Path) -> None:
    first = get_user_memory_store(root=tmp_path / "shared", salt="s1")
    second = get_user_memory_store(root=tmp_path / "shared", salt="s1")
    assert first is second
    other_salt = get_user_memory_store(root=tmp_path / "shared", salt="s2")
    assert other_salt is not first