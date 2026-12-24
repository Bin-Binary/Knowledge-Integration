# /tests/components/internal_knowledge/test_phase4_integration.py
"""Phase 4 验收：四条通道 / 记忆解耦 / 统一桥接 / 离线投影 / 清洁度。"""
from __future__ import annotations

import asyncio
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
_COMPONENTS = REPO_ROOT / "components"
if str(_COMPONENTS) not in sys.path:
    sys.path.insert(0, str(_COMPONENTS))

from components.internal_knowledge.config import load_frame_knowledge_config  # noqa: E402
from components.internal_knowledge.factory import (  # noqa: E402
    build_runtime_memory, create_default_knowledge_engine,
)
from components.internal_knowledge.memory.ops.promote_op import _gate_promote  # noqa: E402
from components.internal_knowledge.memory.router import (  # noqa: E402
    IsomorphicMemoryRouter, MemoryOpContext,
)
from components.internal_knowledge.memory.session_pool import SessionVaultPool  # noqa: E402
from components.internal_knowledge.schemas import FrameDefinition, FrameElement  # noqa: E402
from components.internal_knowledge.schemas.information import Information  # noqa: E402
from components.internal_knowledge.schemas.pipeline_envelope import StorageReceipt  # noqa: E402
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage  # noqa: E402
from graphs.middlewares.knowledge_rag import KnowledgeRagMiddleware  # noqa: E402
from incident_triage import (  # noqa: E402
    FaultTaxonomyConfig, FrameVaultBridge, ProblemTypeDefinition, RoutePath, TriageEngine,
)
from incident_triage.taxonomy import RelationEdge  # noqa: E402
from infra.tools.registry import AggregatedToolRegistry  # noqa: E402
from protocols.knowledge import FrameKnowledgeProtocol  # noqa: E402
from schemas.decision import RouteDecision  # noqa: E402
from scripts.export_framenet_xml import main as export_main  # noqa: E402

MAX_FILE_LINES = 220
PHASE4_FILES = [
    "components/internal_knowledge/factory.py",
    "components/internal_knowledge/memory/session_pool.py",
    "components/incident_triage/bridges/frame_vault_bridge.py",
]


class RecordingEngine:
    def __init__(self) -> None:
        self.calls = []

    async def extract_and_store(self, infos, status: str = "verified") -> None:
        self.calls.append((list(infos), status))


class GateProbeEngine:
    """二阶闸门探针：抽取直接落草稿，枚举与晋升全部委托真实存储"""

    def __init__(self, storage: FrameVaultStorage, drafts: list[FrameDefinition]) -> None:
        self._storage = storage
        self._drafts = drafts
        self.promoted: list[str] = []

    async def extract_and_store(self, infos, status: str = "verified"):
        receipts = []
        for frame in self._drafts:
            target = frame.model_copy(update={"status": status})
            self._storage.create_frame(target)
            receipts.append(
                StorageReceipt(backend_type="frame_vault", saved_locations=[target.frame_name])
            )
        return receipts

    def list_frames(self, status: str | None = None) -> list[FrameDefinition]:
        return self._storage.list_frames(status)

    def promote_frame(self, frame_name: str) -> FrameDefinition:
        self.promoted.append(frame_name)
        return self._storage.update_frame_status(frame_name, "verified")


def _frame(name: str, lus: list[str], status: str = "verified", ids=("info_demo_001",)):
    return FrameDefinition(
        frame_name=name,
        definition=f"{name} 场景",
        status=status,
        frame_elements=[
            FrameElement(name="Agent", definition="执行主体", is_core=True),
            FrameElement(name="Patient", definition="受影响对象", is_core=True),
        ],
        lex_units=lus,
        source_info_ids=list(ids),
    )


def _engine(tmp_path: Path):
    return create_default_knowledge_engine(object(), vault_root=tmp_path / "vault", workspace_root=tmp_path)


def test_phase4_files_and_cleanliness() -> None:
    for relative in PHASE4_FILES:
        path = REPO_ROOT / relative
        lines = len(path.read_text(encoding="utf-8").splitlines())
        assert path.is_file() and lines <= MAX_FILE_LINES, relative
    triage = REPO_ROOT / "components" / "incident_triage"
    assert not (triage / "inbox_writer.py").exists()
    assert not (triage / "wiki_loader.py").exists()
    offenders = [
        path.name
        for path in (REPO_ROOT / "components").rglob("*.py")
        if "inbox_writer" in path.read_text(encoding="utf-8")
        or "wiki_loader" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


@pytest.mark.asyncio
async def test_knowledge_tools_autodiscovered(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    assert isinstance(engine, FrameKnowledgeProtocol)
    engine.storage.create_frame(_frame("Build_dependency_conflict", ["numpy", "distribution"]))
    router = build_runtime_memory(engine, runtime_root=tmp_path / "runtime")
    registry = AggregatedToolRegistry.build_from_catalog(
        packages=("infra.tools",), allowed_roots=[tmp_path],
        runtime_memory=router, knowledge_engine=engine,
    )
    tools = {tool.name: tool for tool in await registry.get_tools_for_agent("local_sandbox_agent")}
    expected = {"knowledge__activate_prefix", "knowledge__inspect", "knowledge__create", "knowledge__update"}
    assert expected <= set(tools)
    payload = json.loads(await tools["knowledge__inspect"].ainvoke(
        {"target": "Build_dependency_conflict", "mode": "frame"}))
    assert payload["found"] is True
    activated = await tools["knowledge__activate_prefix"].ainvoke({"query": "No matching distribution found for numpy"})
    assert "Build_dependency_conflict" in activated


@pytest.mark.asyncio
async def test_knowledge_rag_middleware_injects_three_sources(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    engine.storage.create_frame(_frame("Build_dependency_conflict", ["numpy", "distribution"]))
    router = build_runtime_memory(engine, runtime_root=tmp_path / "runtime")
    await router.store_note(
        session_id="sess_p4", topic="numpy_fix", summary="缺包修复",
        content="No matching distribution found for numpy",
    )
    middleware = KnowledgeRagMiddleware(engine=engine, runtime_memory=router)
    state = {
        "session_id": "sess_p4",
        "route_decision": RouteDecision(target_node="executor", params={"topic": "No matching distribution found for numpy"}),
        "user_profile": {"l3_facts": {"语言偏好": "中文"}},
    }
    captured: dict = {}
    async def next_fn(enriched_state):
        captured.update(enriched_state)
        return {"downstream": True}

    result = await middleware(state, next_fn)
    rag_text = result["rag_context"]
    assert "已激活框架" in rag_text and "会话级工作记忆" in rag_text
    assert "用户级长期偏好" in rag_text and captured["rag_context"] == rag_text


@pytest.mark.asyncio
async def test_memory_isolation_and_async_draft_promotion(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    router = build_runtime_memory(engine, runtime_root=tmp_path / "runtime")
    message = await router.store_note(session_id="sess_iso", topic="note", summary="隔离", content="瞬态记忆")
    info_id = message.split("[MemoryRef: ")[1].split("]")[0]
    assert (tmp_path / "runtime" / "sess_iso" / "notes" / f"{info_id}.md").is_file()
    assert list((tmp_path / "vault").rglob(f"{info_id}.md")) == []
    storage = FrameVaultStorage(tmp_path / "vault")
    pool = SessionVaultPool(runtime_root=tmp_path / "runtime")
    recorder = RecordingEngine()
    promoting = IsomorphicMemoryRouter(MemoryOpContext(pool=pool, global_storage=storage, global_engine=recorder))
    reply = await promoting.promote_to_wiki_candidate(session_id="sess_iso", info_ids=[info_id], problem_context="修复")
    assert "提交至后台知识沉淀队列" in reply
    await asyncio.sleep(0.05)
    assert recorder.calls and recorder.calls[0][1] == "draft"
    fallback = IsomorphicMemoryRouter(MemoryOpContext(pool=pool, global_storage=storage))
    await fallback.promote_to_wiki_candidate(session_id="sess_iso", info_ids=[info_id], problem_context="降级")
    await asyncio.sleep(0.05)
    assert (tmp_path / "vault" / "information" / f"{info_id}.md").is_file()


@pytest.mark.asyncio
async def test_second_order_gate_is_only_promotion_bridge(tmp_path: Path) -> None:
    """二阶约束：草稿框架不得直接转正，只有通过双校验的候选才触达晋升桥梁"""
    storage = FrameVaultStorage(tmp_path / "vault")
    grounded = _frame("Grounded_rollback", ["rollback", "cache"], status="draft")
    fabricated = _frame("Metric_rollback", ["rollback", "cache"], status="draft").model_copy(
        update={"definition": "回滚阈值恒为 7.777 秒"}
    )
    engine = GateProbeEngine(storage, [grounded, fabricated])
    info = Information(
        info_id="info_gate_001",
        information="修复方式：回滚版本并清理缓存，全程未引入数值阈值",
    )
    await engine.extract_and_store([info], status="draft")
    await asyncio.to_thread(
        _gate_promote, engine, [info], ["Grounded_rollback", "Metric_rollback"]
    )
    assert engine.promoted == ["Grounded_rollback"]
    assert [f.frame_name for f in storage.list_frames("verified")] == ["Grounded_rollback"]
    assert [f.frame_name for f in storage.list_frames("draft")] == ["Metric_rollback"]


def test_export_xml_is_single_direction_projection(tmp_path: Path) -> None:
    vault_root = tmp_path / "vault"
    storage = FrameVaultStorage(vault_root)
    storage.create_frame(_frame("Verified_case", ["alpha", "beta"]))
    storage.create_frame(_frame("Draft_case", ["gamma", "delta"], status="draft"))
    before = {p.name: p.read_bytes() for p in (vault_root / "frames").glob("*.json")}
    output_dir = tmp_path / "export"
    args = ["--vault-root", str(vault_root), "--output-dir", str(output_dir)]
    assert export_main(args) == 0
    xml_path = output_dir / load_frame_knowledge_config().export.xml_filename
    names = {node.get("name") for node in ET.parse(xml_path).getroot().findall("frame")}
    assert names == {"Verified_case"}
    assert export_main(args + ["--include-draft"]) == 0
    names = {node.get("name") for node in ET.parse(xml_path).getroot().findall("frame")}
    assert names == {"Verified_case", "Draft_case"}
    after = {p.name: p.read_bytes() for p in (vault_root / "frames").glob("*.json")}
    assert before == after


def test_bridge_solutions_and_draft_evolution_loop(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    bridge = FrameVaultBridge(engine)
    info_id = engine.save_information("root_cause", "修复方式：升级依赖版本并清理缓存")
    engine.storage.create_frame(_frame("Build_dependency_conflict", ["numpy", "distribution"], ids=[info_id]))
    solutions = bridge.search_solutions("Build_dependency_conflict", 3)
    assert solutions[0].solution_id == "Build_dependency_conflict"
    assert "升级依赖版本" in solutions[0].content
    card_id = bridge.save_debug_card({"incident_id": "INC-P4"})
    assert (tmp_path / "vault" / "instances" / f"{card_id}.jsonl").is_file()
    payload = {
        "unknown_fragments": ["mysteryerror while assembling"],
        "llm_proposal": {"proposal_type": "new_problem_type", "problem_type": "mystery_failure",
                         "patterns": ["mysteryerror", "assemblerpanic"], "summary": "未知崩溃"},
    }
    proposal_id = bridge.emit_debug_proposal(payload)
    assert proposal_id.startswith("mystery_failure__")
    assert engine.inspect_frame("Mystery_failure").frame.status == "draft"
    assert engine.search_catalog("Mystery_failure") == []
    assert engine.activate_prefix("mysteryerror happened").is_activated is False
    assert engine.activate_prefix("mysteryerror happened", include_draft=True).is_activated is True
    assert bridge.delegate_verification(proposal_id, {"verified": True}).startswith("VERIFY-")
    assert engine.inspect_frame("Mystery_failure").frame.status == "verified"
    assert engine.search_catalog("Mystery_failure")


def test_triage_causal_pruning_locks_upstream() -> None:
    taxonomy = FaultTaxonomyConfig(
        problem_types=[
            ProblemTypeDefinition(problem_type="artifact_missing", category="build", patterns=[r"artget error.*source file not exist: (?P<artifact_path>\S+)"]),
            ProblemTypeDefinition(problem_type="compile_error", category="build", patterns=[r"fatal error: (?P<header>\S+): No such file or directory"]),
        ],
        relations=[RelationEdge(source_frame="Artifact_missing", target_frame="Compile_error")],
    )
    engine = TriageEngine(taxonomy=taxonomy)
    raw_log = "\n".join([
        "artget error. source file not exist: /tmp/tool_links/artget",
        "fatal error: glog/logging.h: No such file or directory",
    ])
    envelope = engine.triage(raw_log, "INC-P4")
    assert envelope.classification.route_path is RoutePath.DIRECT_LOCKED
    assert [item.problem_type for item in envelope.classification.candidates] == ["artifact_missing"]
    assert envelope.diagnostics["pruned_downstream_types"] == ["compile_error"]