# /tests/components/internal_knowledge/test_phase1_creation.py
"""Phase 1 验收：数据契约不变量 + 新建阶段存储内核 + 注册表自愈 + 行数规范。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

import pytest
from pydantic import ValidationError

from components.internal_knowledge.schemas.frame import (
    MIN_LEX_UNITS_FOR_LEXICAL,
    SEED_SOURCE_ID,
    FrameDefinition,
    FrameElement,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.storage import frame_vault_storage
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage

REPO_ROOT = Path(__file__).resolve().parents[3]
COMPONENT_ROOT = REPO_ROOT / "components" / "internal_knowledge"
MAX_FILE_LINES = 220

PHASE1_FILES = [
    COMPONENT_ROOT / "schemas" / "frame.py",
    COMPONENT_ROOT / "schemas" / "pipeline_envelope.py",
    COMPONENT_ROOT / "schemas" / "__init__.py",
    COMPONENT_ROOT / "protocols.py",
    COMPONENT_ROOT / "__init__.py",
    COMPONENT_ROOT / "storage" / "__init__.py",
    COMPONENT_ROOT / "storage" / "framenet_seeder.py",
    COMPONENT_ROOT / "storage" / "information_archive.py",
    COMPONENT_ROOT / "storage" / "frame_vault_storage.py",
    COMPONENT_ROOT / "memory" / "session_pool.py",
    COMPONENT_ROOT / "memory" / "ops" / "store_op.py",
    COMPONENT_ROOT / "memory" / "ops" / "checkpoint_op.py",
    COMPONENT_ROOT / "memory" / "ops" / "search_read_op.py",
    COMPONENT_ROOT / "memory" / "ops" / "promote_op.py",
    COMPONENT_ROOT / "memory" / "router.py",
    COMPONENT_ROOT / "acquisition" / "composite_acquirer.py",
    COMPONENT_ROOT / "acquisition" / "registry.py",
]


def _fe(name: str, core: bool = True) -> FrameElement:
    return FrameElement(name=name, definition=f"{name} 的语义定义", is_core=core)


def _frame(
    frame_name: str,
    elements: Optional[List[FrameElement]] = None,
    lex_units: Optional[List[str]] = None,
    relations: Optional[List[FrameOutgoingRelation]] = None,
    is_lexical: bool = True,
    source_info_ids: Optional[List[str]] = None,
) -> FrameDefinition:
    return FrameDefinition(
        frame_name=frame_name,
        definition=f"{frame_name} 场景的参与者与状态流转",
        is_lexical=is_lexical,
        frame_elements=elements or [_fe("Agent"), _fe("Patient"), _fe("Time", core=False)],
        lex_units=lex_units if lex_units is not None else ["alpha.v", "beta.n"],
        relations=relations or [],
        source_info_ids=source_info_ids or ["info_demo_001"],
    )


def _inherits(target: str) -> FrameOutgoingRelation:
    return FrameOutgoingRelation(relation_type=FrameRelationType.INHERITANCE, target_frame=target)


def test_schema_invariants() -> None:
    valid = _frame("Code_refactoring")
    assert len(valid.core_elements) == 2 and len(valid.peripheral_elements) == 1
    assert not valid.is_seed

    with pytest.raises(ValidationError):
        _frame("Too_few_lus", lex_units=["alpha.v"])
    assert MIN_LEX_UNITS_FOR_LEXICAL == 2

    non_lexical = _frame("Rpc_exchange_scenario", lex_units=[], is_lexical=False)
    assert non_lexical.lex_units == [] and non_lexical.is_lexical is False

    with pytest.raises(ValidationError):
        _frame("No_core_fe", elements=[_fe("Time", core=False)])
    with pytest.raises(ValidationError):
        _frame("Self_loop", relations=[_inherits("Self_loop")])


def test_atomic_persistence_and_identity(tmp_path: Path) -> None:
    storage = FrameVaultStorage(tmp_path)
    info = Information(
        info_id="info_demo_001", information="原始切片正文", topic="demo", source=None
    )
    paths = storage.save_informations([info])
    assert paths and Path(paths[0]).name == "info_demo_001.md"
    assert "原始切片正文" in Path(paths[0]).read_text(encoding="utf-8")
    assert not list((tmp_path / "information").glob("*.tmp"))

    frame = _frame("Code_refactoring")
    storage.create_frame(frame)
    frame_file = tmp_path / "frames" / "Code_refactoring.json"
    assert frame_file.is_file()
    payload = json.loads(frame_file.read_text(encoding="utf-8"))
    assert payload["frame_name"] == "Code_refactoring"

    with pytest.raises(FileExistsError):
        storage.create_frame(frame)


def test_nltk_lazy_cascade(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seed = _frame(
        "Translating",
        elements=[_fe("Translator"), _fe("Source"), _fe("Target")],
        lex_units=["translate.v", "translation.n"],
        source_info_ids=[SEED_SOURCE_ID],
    )
    monkeypatch.setattr(
        frame_vault_storage,
        "materialize_native_frame",
        lambda name: seed if name == "Translating" else None,
    )

    storage = FrameVaultStorage(tmp_path)
    child = _frame(
        "Code_refactoring",
        elements=[_fe("Refactorer"), _fe("Code"), _fe("Intent")],
        relations=[_inherits("Translating")],
    )
    storage.create_frame(child, cascade_seed=True)

    assert (tmp_path / "frames" / "Translating.json").is_file()
    index = json.loads((tmp_path / "frame_index.json").read_text(encoding="utf-8"))
    assert index["total_frames"] == 2
    assert index["frames"]["Translating"]["source"] == "framenet_v17"
    assert index["frames"]["Code_refactoring"]["source"] == "domain_extracted"


def test_inheritance_completeness_blocked(tmp_path: Path) -> None:
    storage = FrameVaultStorage(tmp_path)
    parent = _frame(
        "Parent_frame",
        elements=[_fe("Agent"), _fe("Patient"), _fe("Instrument")],
        is_lexical=False,
        lex_units=[],
    )
    storage.create_frame(parent)

    child = _frame(
        "Thin_child",
        elements=[_fe("Agent")],
        relations=[_inherits("Parent_frame")],
        is_lexical=False,
        lex_units=[],
    )
    with pytest.raises(ValueError):
        storage.create_frame(child)


def test_index_self_healing(tmp_path: Path) -> None:
    storage = FrameVaultStorage(tmp_path)
    storage.create_frame(_frame("Alpha_frame"))
    storage.create_frame(_frame("Beta_frame"))
    index_path = tmp_path / "frame_index.json"
    assert index_path.is_file()
    index_path.unlink()

    rebuilt = FrameVaultStorage(tmp_path)
    index = json.loads(index_path.read_text(encoding="utf-8"))
    assert index["total_frames"] == 2
    assert set(index["frames"]) == {"Alpha_frame", "Beta_frame"}
    catalog = rebuilt.get_frame_catalog()
    assert "Alpha_frame" in catalog and "Beta_frame" in catalog


def test_phase1_file_line_limits() -> None:
    for path in PHASE1_FILES:
        assert path.is_file(), f"缺少 Phase 1 文件: {path}"
        line_count = len(path.read_text(encoding="utf-8").splitlines())
        assert line_count <= MAX_FILE_LINES, f"{path.name} 行数 {line_count} 超出 {MAX_FILE_LINES}"