# /tests/components/internal_knowledge/test_phase3_activation.py
"""Phase 3 验收：内聚配置/路径锚定/NLTK 降级 + 双轨计分 + 四步收敛 + Q2/Q3/Q4 + 插件热替换。"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import pytest

from components.internal_knowledge.activation.prefix_compiler import PrefixCompiler
from components.internal_knowledge.activation.plugins.bilingual_normalizer import (
    BilingualNormalizer,
)
from components.internal_knowledge.activation.registry import (
    ActivationPluginRegistry,
    ActivationStage,
)
from components.internal_knowledge.config import (
    REPO_ROOT,
    FrameKnowledgeConfig,
    load_frame_knowledge_config,
    resolve_repo_relative_path,
)
from components.internal_knowledge.schemas.frame import (
    FrameDefinition,
    FrameElement,
    FrameOutgoingRelation,
    FrameRelationType,
)
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage

COMPONENT_ROOT = REPO_ROOT / "components" / "internal_knowledge"
MAX_FILE_LINES = 220
ACTIVATION_FILES = [
    "config.py",
    "storage/vault_query.py",
    "storage/frame_vault_storage.py",
    "activation/__init__.py",
    "activation/models.py",
    "activation/registry.py",
    "activation/prefix_compiler.py",
    "activation/plugins/__init__.py",
    "activation/plugins/bilingual_normalizer.py",
    "activation/plugins/four_step_converger.py",
    "activation/plugins/markdown_renderer.py",
]


def _fe(name: str, core: bool = True) -> FrameElement:
    return FrameElement(name=name, definition=f"{name} 的语义定义", is_core=core)


def _inherits(target: str) -> FrameOutgoingRelation:
    return FrameOutgoingRelation(relation_type=FrameRelationType.INHERITANCE, target_frame=target)


def _frame(
    frame_name: str,
    lex_units: List[str],
    relations: Optional[List[FrameOutgoingRelation]] = None,
    status: str = "verified",
    info_ids: Optional[List[str]] = None,
) -> FrameDefinition:
    return FrameDefinition(
        frame_name=frame_name,
        definition=f"{frame_name} 场景的参与者与状态流转",
        status=status,
        frame_elements=[_fe("Agent"), _fe("Patient")],
        lex_units=lex_units,
        relations=relations or [],
        source_info_ids=info_ids or ["info_demo_001"],
    )


def _storage(vault: Path, frames: List[FrameDefinition], infos: Optional[List[Information]] = None) -> FrameVaultStorage:
    storage = FrameVaultStorage(vault)
    if infos:
        storage.save_informations(infos)
    for frame in frames:
        storage.create_frame(frame, cascade_seed=False)
    return storage


def _config(vault: Path) -> FrameKnowledgeConfig:
    base = load_frame_knowledge_config()
    storage_cfg = base.storage.model_copy(update={"vault_root": str(vault)})
    return base.model_copy(update={"storage": storage_cfg})


def _compiler(vault: Path, storage: FrameVaultStorage) -> PrefixCompiler:
    return PrefixCompiler(storage, config=_config(vault))


def test_config_anchor_and_nltk_degrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRAME_VAULT_ROOT", raising=False)
    config = load_frame_knowledge_config()
    assert config.storage.vault_root == "../workspace/knowledge_vault/frame_vault"
    resolved_vault_root = resolve_repo_relative_path(config.storage.vault_root)
    assert resolved_vault_root.is_absolute()
    assert resolved_vault_root == (REPO_ROOT / "../workspace/knowledge_vault/frame_vault").resolve()
    assert resolved_vault_root.parent.parent.name == "workspace"
    assert COMPONENT_ROOT not in resolved_vault_root.parents
    monkeypatch.setenv("FRAME_VAULT_ROOT", str(tmp_path / "override_vault"))
    assert load_frame_knowledge_config().storage.vault_root == str(tmp_path / "override_vault")
    try:
        import nltk
    except ImportError:
        nltk = None
    if nltk is not None:
        monkeypatch.setattr(nltk.data, "path", [])
    normalizer = BilingualNormalizer(_config(tmp_path / "vault"))
    assert normalizer._lemmatizer is None
    assert "refactor" in normalizer.normalize("refactoring tests").en_tokens


def test_scenario1_dual_track_resonance_and_diffusion(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [
        _frame("Translating", ["translate.v", "translation.n"]),
        _frame("File_system", ["file.n", "filesystem.n"]),
        _frame("Code_refactoring", ["refactor.v", "重构.v"], relations=[_inherits("Translating")]),
    ])
    result = _compiler(tmp_path / "vault", storage).activate_prefix(
        "帮我重构这个模块，做一下 refactor in this file"
    )
    assert result.is_activated is True
    names = [entry.frame_name for entry in result.entry_frames]
    assert names == ["Code_refactoring"]
    assert result.entry_frames[0].score == pytest.approx(2.2)
    assert result.entry_frames[0].matched_tracks == ["en", "zh"]
    assert "File_system" not in names
    assert "Translating" in result.diffused_frames


def test_scenario2_parent_child_topology_absorption(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [
        _frame("Translating", ["translate.v", "翻译.v"]),
        _frame("Code_refactoring", ["refactor.v", "重构.v"], relations=[_inherits("Translating")]),
    ])
    result = _compiler(tmp_path / "vault", storage).activate_prefix("重构 refactor translate 翻译")
    assert result.is_activated is True
    assert [entry.frame_name for entry in result.entry_frames] == ["Code_refactoring"]
    assert result.entry_frames[0].score == pytest.approx(3.3)


def test_q2_load_contents_hydration(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [], infos=[
        Information(info_id="info_alpha", information="alpha body", topic="demo", source=None),
    ])
    hydrated = storage.load_contents(["info_alpha", "info_missing"])
    assert "alpha body" in hydrated
    assert "[NOT_FOUND: info_missing]" in hydrated
    truncated = storage.load_contents(["info_alpha"], max_chars_per_info=4)
    assert truncated.endswith("...") and "alpha body" not in truncated


def test_q3_inspect_frame_topology(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [
        _frame("Root", ["root.v", "root.n"]),
        _frame("Mid", ["mid.v", "mid.n"], relations=[_inherits("Root")]),
        _frame("Leaf", ["leaf.v", "leaf.n"], relations=[_inherits("Mid")]),
    ])
    upstream = storage.inspect_frame("Leaf", direction="upstream", hops=2)
    assert {name for _, name in upstream.upstream} == {"Mid", "Root"}
    downstream = storage.inspect_frame("Root", direction="downstream", hops=2)
    assert {name for _, name in downstream.downstream} == {"Mid", "Leaf"}
    assert downstream.frame is not None and downstream.frame.frame_name == "Root"


def test_q4_search_catalog(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [
        _frame("Code_refactoring", ["refactor.v", "重构.v"]),
        _frame("Draft_frame", ["draft.v", "draft.n"], status="draft"),
    ])
    assert {entry["frame_name"] for entry in storage.search_catalog()} == {"Code_refactoring"}
    assert {entry["frame_name"] for entry in storage.search_catalog(include_draft=True)} == {
        "Code_refactoring", "Draft_frame",
    }
    assert [entry["frame_name"] for entry in storage.search_catalog(keyword="refactor")] == ["Code_refactoring"]


def test_plugin_hot_swap_renderer(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [_frame("Code_refactoring", ["refactor.v", "重构.v"])])

    @ActivationPluginRegistry.register(ActivationStage.RENDER, "minimal_renderer")
    class MinimalRenderer:
        def __init__(self, storage: FrameVaultStorage) -> None:
            self._storage = storage

        def render(self, entry_frames, max_hops):
            return [], [], f"MINIMAL:{entry_frames[0].frame_name}"

    compiler = _compiler(tmp_path / "vault", storage)
    default = compiler.activate_prefix("重构 refactor")
    swapped = compiler.activate_prefix("重构 refactor", renderer_name="minimal_renderer")
    assert default.rendered_prefix != swapped.rendered_prefix
    assert swapped.rendered_prefix == "MINIMAL:Code_refactoring"


def test_not_activated_and_line_budget(tmp_path: Path) -> None:
    storage = _storage(tmp_path / "vault", [_frame("Code_refactoring", ["refactor.v", "重构.v"])])
    result = _compiler(tmp_path / "vault", storage).activate_prefix("完全无关的查询")
    assert result.is_activated is False
    assert result.rendered_prefix == "" and result.entry_frames == []
    for relative in ACTIVATION_FILES:
        lines = len((COMPONENT_ROOT / relative).read_text(encoding="utf-8").splitlines())
        assert lines <= MAX_FILE_LINES, f"{relative} 超过 {MAX_FILE_LINES} 行: {lines}"