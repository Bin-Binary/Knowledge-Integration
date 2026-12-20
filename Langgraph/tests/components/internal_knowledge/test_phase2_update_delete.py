# /tests/components/internal_knowledge/test_phase2_update_delete.py
"""Phase 2 验收：更新阶段 U1/U2/U3/U4 + 删除阶段 D1-D4 + 自愈健康检查。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

import pytest

from components.internal_knowledge.schemas.frame import (
    SEED_SOURCE_ID,
    DeletePolicy,
    FrameDefinition,
    FrameElement,
    FrameInUseError,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.storage import vault_integrity
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage


def _fe(name: str, core: bool = True) -> FrameElement:
    return FrameElement(name=name, definition=f"{name} 的语义定义", is_core=core)


def _frame(
    frame_name: str,
    *,
    lex_units: Optional[List[str]] = None,
    relations: Optional[List[FrameOutgoingRelation]] = None,
    is_lexical: bool = True,
    info_ids: Optional[List[str]] = None,
) -> FrameDefinition:
    return FrameDefinition(
        frame_name=frame_name,
        definition=f"{frame_name} 场景的参与者与状态流转",
        is_lexical=is_lexical,
        frame_elements=[_fe("Agent"), _fe("Patient"), _fe("Time", core=False)],
        lex_units=lex_units if lex_units is not None else ["alpha.v", "beta.n"],
        relations=relations or [],
        source_info_ids=info_ids or ["info_demo_001"],
    )


def _rel(relation_type: FrameRelationType, target: str) -> FrameOutgoingRelation:
    return FrameOutgoingRelation(relation_type=relation_type, target_frame=target)


def _store(tmp_path: Path, info_ids: List[str]) -> FrameVaultStorage:
    storage = FrameVaultStorage(tmp_path)
    storage.save_informations(
        [Information(info_id=i, information=f"{i} 原文正文", topic="demo") for i in info_ids]
    )
    return storage


def _load(tmp_path: Path, frame_name: str) -> dict:
    return json.loads((tmp_path / "frames" / f"{frame_name}.json").read_text(encoding="utf-8"))


def test_u1_enrich_is_idempotent(tmp_path: Path) -> None:
    storage = _store(tmp_path, ["info_a", "info_b"])
    frame = _frame("Code_refactoring", lex_units=["refactor.v", "cleanup.n"], info_ids=["info_a"])
    storage.create_frame(frame)
    storage.create_frame(_frame("Helper_frame"))
    core_before = [(element.name, element.is_core) for element in frame.core_elements]
    first = storage.enrich_frame(
        "Code_refactoring",
        new_lex_units=["refactor.n", "refactor.v"],
        new_info_ids=["info_b", "info_a"],
        new_relations=[_rel(FrameRelationType.USING, "Helper_frame")],
    )
    second = storage.enrich_frame(
        "Code_refactoring",
        new_lex_units=["refactor.n"],
        new_info_ids=["info_b"],
        new_relations=[_rel(FrameRelationType.USING, "Helper_frame")],
    )
    assert first.definition == second.definition == frame.definition
    assert [(element.name, element.is_core) for element in second.core_elements] == core_before
    assert second.lex_units == ["refactor.v", "cleanup.n", "refactor.n"]
    assert second.source_info_ids == ["info_a", "info_b"]
    assert [relation.target_frame for relation in second.relations] == ["Helper_frame"]


def test_u2_split_migrate(tmp_path: Path) -> None:
    storage = _store(tmp_path, ["info_a", "info_b", "info_c"])
    parent = _frame(
        "Workflow_scenario",
        lex_units=["flow.n", "process.n", "run.v"],
        info_ids=["info_a", "info_b", "info_c"],
    )
    storage.create_frame(parent)
    child = _frame(
        "Batch_workflow",
        lex_units=["process.n"],
        is_lexical=False,
        relations=[_rel(FrameRelationType.INHERITANCE, "Workflow_scenario")],
        info_ids=["info_b"],
    )
    storage.split_migrate_frame(
        "Workflow_scenario",
        child_frames=[child],
        migrated_info_ids=["info_b"],
        migrated_lex_units=["process.n"],
    )
    assert (tmp_path / "frames" / "Batch_workflow.json").is_file()
    payload = _load(tmp_path, "Workflow_scenario")
    assert payload["source_info_ids"] == ["info_a", "info_c"]
    assert payload["lex_units"] == ["flow.n", "run.v"]
    index = json.loads((tmp_path / "frame_index.json").read_text(encoding="utf-8"))
    assert index["total_frames"] == 2


def test_u3_cycle_guard_and_strength_override(tmp_path: Path) -> None:
    storage = FrameVaultStorage(tmp_path)
    storage.create_frame(_frame("Alpha_frame"))
    storage.create_frame(_frame("Beta_frame"))
    storage.create_frame(_frame("Gamma_frame"))
    storage.enrich_frame(
        "Beta_frame", new_relations=[_rel(FrameRelationType.INHERITANCE, "Alpha_frame")]
    )
    with pytest.raises(ValueError, match="环路"):
        storage.enrich_frame(
            "Alpha_frame", new_relations=[_rel(FrameRelationType.INHERITANCE, "Beta_frame")]
        )
    storage.enrich_frame("Alpha_frame", new_relations=[_rel(FrameRelationType.PRECEDES, "Beta_frame")])
    storage.enrich_frame("Beta_frame", new_relations=[_rel(FrameRelationType.PRECEDES, "Alpha_frame")])
    storage.enrich_frame(
        "Gamma_frame", new_relations=[_rel(FrameRelationType.SEE_ALSO, "Alpha_frame")]
    )
    upgraded = storage.enrich_frame(
        "Gamma_frame", new_relations=[_rel(FrameRelationType.USING, "Alpha_frame")]
    )
    downgraded = storage.enrich_frame(
        "Gamma_frame", new_relations=[_rel(FrameRelationType.SEE_ALSO, "Alpha_frame")]
    )
    assert upgraded.relations[0].relation_type is FrameRelationType.USING
    assert downgraded.relations[0].relation_type is FrameRelationType.USING


def test_d1_d2_delete_policies_and_shared_info(tmp_path: Path) -> None:
    storage = _store(tmp_path, ["info_shared", "info_mid_only"])
    storage.create_frame(_frame("Base_frame", is_lexical=False, lex_units=[]))
    storage.create_frame(
        _frame(
            "Mid_frame",
            relations=[_rel(FrameRelationType.INHERITANCE, "Base_frame")],
            info_ids=["info_shared", "info_mid_only"],
        )
    )
    storage.create_frame(
        _frame(
            "Leaf_frame",
            relations=[_rel(FrameRelationType.INHERITANCE, "Mid_frame")],
            info_ids=["info_shared"],
        )
    )
    with pytest.raises(FrameInUseError) as caught:
        storage.delete_frame("Mid_frame")
    assert caught.value.referencing_frames == ["Leaf_frame"]
    assert storage.delete_frame("Mid_frame", policy=DeletePolicy.REPARENT) == ["info_mid_only"]
    leaf = _load(tmp_path, "Leaf_frame")
    assert [relation["target_frame"] for relation in leaf["relations"]] == ["Base_frame"]
    assert (tmp_path / "information" / "info_shared.md").is_file()
    assert not (tmp_path / "information" / "info_mid_only.md").exists()
    assert list((tmp_path / ".trash").rglob("Mid_frame.json"))
    assert storage.delete_frame("Leaf_frame") == ["info_shared"]
    assert not (tmp_path / "information" / "info_shared.md").exists()


def test_d3_information_cascade_delete(tmp_path: Path) -> None:
    storage = _store(tmp_path, ["info_a", "info_b"])
    storage.create_frame(_frame("Keep_frame", info_ids=["info_a"]))
    storage.create_frame(_frame("Orphan_frame", info_ids=["info_b"]))
    assert storage.delete_informations(["info_b"]) == ["Orphan_frame"]
    assert not (tmp_path / "frames" / "Orphan_frame.json").exists()
    assert not (tmp_path / "information" / "info_b.md").exists()
    index = json.loads((tmp_path / "frame_index.json").read_text(encoding="utf-8"))
    assert index["total_frames"] == 1


def test_d4_seed_frame_protection(tmp_path: Path) -> None:
    storage = FrameVaultStorage(tmp_path)
    storage.create_frame(_frame("Translating", info_ids=[SEED_SOURCE_ID]))
    with pytest.raises(PermissionError, match="种子框架受保护"):
        storage.delete_frame("Translating")
    assert (tmp_path / "frames" / "Translating.json").is_file()
    assert storage.delete_informations(["info_other"]) == []
    assert (tmp_path / "frames" / "Translating.json").is_file()
    assert storage.delete_frame("Translating", force_seed=True) == []
    assert not (tmp_path / "frames" / "Translating.json").exists()


def test_integrity_self_heal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seed = _frame("Process", info_ids=[SEED_SOURCE_ID])
    monkeypatch.setattr(
        vault_integrity,
        "materialize_native_frame",
        lambda name: seed if name == "Process" else None,
    )
    storage = _store(tmp_path, ["info_a"])
    storage.create_frame(
        _frame("Data_processing", relations=[_rel(FrameRelationType.USING, "Process")], info_ids=["info_a"])
    )
    index_path = tmp_path / "frame_index.json"
    index_path.write_text("{ corrupted", encoding="utf-8")
    report = storage.verify_integrity()
    assert report.index_rebuilt is True
    assert report.healed_seeds == ["Process"]
    assert report.dangling_relations == []
    assert report.is_healthy is True
    assert report.total_frames == 2
    assert (tmp_path / "frames" / "Process.json").is_file()
    assert json.loads(index_path.read_text(encoding="utf-8"))["total_frames"] == 2