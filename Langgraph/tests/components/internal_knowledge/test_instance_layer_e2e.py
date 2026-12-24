# /tests/components/internal_knowledge/test_instance_layer_e2e.py
"""实例层端到端验收：投料 → 回填 → 投影重建（确定性 / 幂等 / 逐字可水合）。"""
from __future__ import annotations

import asyncio
import json
import sys
import warnings
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
_COMPONENTS = REPO_ROOT / "components"
if str(_COMPONENTS) not in sys.path:
    sys.path.insert(0, str(_COMPONENTS))

from components.corpus_distiller import MultiSourceCorpusDistiller, ingest_direct_text  # noqa: E402
from components.internal_knowledge.schemas.frame import FrameDefinition, FrameElement  # noqa: E402
from components.internal_knowledge.schemas.lex_unit import (  # noqa: E402
    BoundFrame, FeRealization, LexUnitDefinition, Valence,
)
from components.internal_knowledge.storage import corpus_landing, instance_ingest, vault_io  # noqa: E402
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage  # noqa: E402
from infra.tools.frame_knowledge_tools import FrameKnowledgeToolProvider  # noqa: E402

SOURCE_ID = "loomis_demo"
FRAME_NAME = "CraniumGeometry"
LU_NAMES = ("pivot.n", "axis.n")
MAX_FILE_LINES = 220
CORPUS_BODY = """# 头部空间几何底座

## 1. 局部三维坐标系

* **原点（Origin / Pivot）**：主颅骨球体的几何中心。
* **X 轴（Transverse Ear Axis）**：贯穿左右两侧的水平轴。
* **Y 轴（Sagittal Gaze Axis）**：指向面部正前方的轴。

## 2. 削平面几何

* 两侧切面自 Pivot 向外扩展，形成对称的削平平面。
"""


@pytest.fixture(scope="module")
def distiller() -> MultiSourceCorpusDistiller:
    return MultiSourceCorpusDistiller()


def _layout(root: Path) -> vault_io.VaultLayout:
    layout = vault_io.VaultLayout(
        root=root,
        frames_dir=root / vault_io.FRAMES_DIR_NAME,
        information_dir=root / vault_io.INFORMATION_DIR_NAME,
        index_path=root / vault_io.FRAME_INDEX_FILENAME,
    )
    layout.ensure_dirs()
    return layout


def _landed_storage(tmp_path: Path, distiller: MultiSourceCorpusDistiller) -> FrameVaultStorage:
    root = tmp_path / "vault"
    storage = FrameVaultStorage(root)
    corpus_landing.land_body(_layout(root), CORPUS_BODY, source_info_id=SOURCE_ID, distiller=distiller)
    return storage


def _bind_layers(storage: FrameVaultStorage) -> None:
    storage.create_frame(
        FrameDefinition(
            frame_name=FRAME_NAME,
            definition="以主颅球体为刚体，通过枢轴与三正交轴刻画头部朝向的场景",
            frame_elements=[
                FrameElement(name="Origin", definition="颅球几何中心，所有旋转的枢轴点", is_core=True),
                FrameElement(name="Axis", definition="贯穿颅球的正交穿心轴", is_core=False),
            ],
            lex_units=list(LU_NAMES),
            source_info_ids=[SOURCE_ID],
        )
    )
    for name in LU_NAMES:
        storage.save_lex_unit(
            LexUnitDefinition(
                name=name,
                pos="N",
                definition="颅球旋转所绕的几何中心或参考轴",
                bound_frames=[BoundFrame(frame_name=FRAME_NAME, allowed_fes=["Origin", "Axis"])],
                valences=[
                    Valence(
                        frame_name=FRAME_NAME,
                        fe_realizations={
                            "Axis": [FeRealization(pattern=r"(?P<FE>X\s*轴)", syntax_type="NP_Axis")]
                        },
                    )
                ],
            )
        )


def _mtime_snapshot(root: Path) -> dict:
    names = ("instances", "lex_units", "frames", "publish")
    return {
        f"{folder}/{path.name}": path.stat().st_mtime_ns
        for folder in names
        for path in sorted((root / folder).glob("*"))
        if path.is_file()
    }


def test_land_body_lands_verbatim_instances_only(tmp_path: Path, distiller) -> None:
    root = tmp_path / "vault"
    layout = _layout(root)
    report = corpus_landing.land_body(layout, CORPUS_BODY, source_info_id=SOURCE_ID, distiller=distiller)

    assert report.source_info_id == SOURCE_ID
    assert report.landed_records > 0
    assert report.samples
    assert isinstance(report.lu_candidates, list)

    records = FrameVaultStorage(root).load_instance_lines(SOURCE_ID)
    body_lines = {line.rstrip() for line in CORPUS_BODY.split("\n") if line.strip()}
    assert all(record.text_raw in body_lines for record in records)
    assert not any("<" in record.text_raw and ">" in record.text_raw for record in records)
    assert all(record.bind_status.value == "Created" for record in records)
    assert {record.anno_id for record in records} == {
        instance_ingest.derive_anno_id(SOURCE_ID, record.line_no, record.text_raw)
        for record in records
    }
    assert not list(layout.information_dir.glob("*.md"))

    path = layout.instances_dir / f"{SOURCE_ID}.jsonl"
    before = path.stat().st_mtime_ns
    again = corpus_landing.land_body(layout, CORPUS_BODY, source_info_id=SOURCE_ID, distiller=distiller)
    assert again.landed_records == 0
    assert path.stat().st_mtime_ns == before


def test_storage_land_corpus_file_entry(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    storage = FrameVaultStorage(root)
    corpus = tmp_path / f"{SOURCE_ID}.md"
    corpus.write_text(CORPUS_BODY, encoding="utf-8")

    report = storage.land_corpus(str(corpus))
    assert report["source_info_id"] == SOURCE_ID
    assert report["landed_records"] > 0
    assert storage.list_instance_sources() == [SOURCE_ID]
    assert storage.load_anno_index()


def test_backfill_binds_instances_and_rebuilds_projections(tmp_path: Path, distiller) -> None:
    root = tmp_path / "vault"
    storage = _landed_storage(tmp_path, distiller)
    _bind_layers(storage)

    report = storage.backfill_instances()
    assert report["violations"] == []
    assert report["bound_records"] > 0

    bound = [
        record for record in storage.load_instance_lines(SOURCE_ID)
        if record.bind_status.value != "Created"
    ]
    assert bound and all(record.frame_name == FRAME_NAME for record in bound)
    assert any(record.lu in LU_NAMES for record in bound)
    assert any(label.fe == "Axis" and label.span_text.strip() == "X 轴"
               for record in bound for label in record.labels)

    projection = storage.rebuild_projections()
    assert projection.is_clean and projection.violations == []
    assert set(projection.updated_lex_units) == set(LU_NAMES)

    unit = storage.load_lex_unit("axis.n")
    assert 0 < len(unit.annotations) <= 20
    assert all(annotation.frame_name == FRAME_NAME for annotation in unit.annotations)
    index = storage.load_anno_index()
    assert {record.anno_id for record in bound} <= set(index)
    assert storage.inspect_frame(FRAME_NAME).frame.source_info_ids == [SOURCE_ID]

    before = _mtime_snapshot(root)
    rerun = storage.backfill_instances()
    stable = storage.rebuild_projections()
    assert rerun["bound_records"] == 0 and rerun["updated_sources"] == []
    assert stable.is_clean and stable.updated_frames == [] and not stable.anno_index_rebuilt
    assert _mtime_snapshot(root) == before


def test_ingest_channels_land_instances_not_information(tmp_path: Path, distiller) -> None:
    root = tmp_path / "vault"
    text = (
        "2026-01-01 10:00:00 [ERROR] failed to connect to db 10.0.0.5:5432\n"
        "2026-01-01 10:00:01 [ERROR] retry window exhausted after 3 attempts\n"
    )
    units = ingest_direct_text(distiller, text, vault_root=root, suffix=".log", source_info_id="demo_log")
    assert units and {unit.info_id for unit in units} == {"demo_log"}

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        from components.corpus_distiller import ingest_file
        corpus = tmp_path / "legacy.md"
        corpus.write_text(CORPUS_BODY, encoding="utf-8")
        ingest_file(distiller, corpus, information_dir=root / "information")
    assert any(issubclass(item.category, DeprecationWarning) for item in caught)

    assert sorted(path.name for path in (root / "instances").glob("*.jsonl")) == [
        "demo_log.jsonl", f"{corpus.stem}.jsonl",
    ]
    assert not list((root / "information").glob("*.md"))


class _StorageEngine:
    """最小协议桩：工具层调用直通真实存储，验证工具 → 存储接线而非另起实现"""

    def __init__(self, storage: FrameVaultStorage) -> None:
        self._storage = storage

    def land_corpus(self, corpus_path: str, *, source_info_id: str = "", min_log_freq: int = 1):
        return self._storage.land_corpus(
            corpus_path, source_info_id=source_info_id, min_log_freq=min_log_freq
        )

    def list_instance_sources(self):
        return self._storage.list_instance_sources()

    def load_instance_lines(self, source_info_id: str, limit: int = 0):
        return self._storage.load_instance_lines(source_info_id, limit=limit)

    def list_lex_units(self):
        return self._storage.list_lex_units()

    def backfill_instances(self):
        return self._storage.backfill_instances()

    def rebuild_projections(self):
        return self._storage.rebuild_projections()


def test_tool_surface_exposes_instance_capabilities(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    storage = FrameVaultStorage(root)
    corpus = tmp_path / f"{SOURCE_ID}.md"
    corpus.write_text(CORPUS_BODY, encoding="utf-8")
    provider = FrameKnowledgeToolProvider(_StorageEngine(storage))

    created = json.loads(asyncio.run(provider._create(mode="from_instances", corpus_path=str(corpus))))
    assert created["mode"] == "from_instances" and created["landed_records"] > 0

    sources = json.loads(asyncio.run(provider._inspect(mode="instances")))
    assert sources["sources"] == [SOURCE_ID]

    lines = json.loads(asyncio.run(provider._inspect(mode="instances", target=SOURCE_ID, limit=3)))
    assert 0 < lines["total"] <= 3 and lines["records"][0]["text_raw"]

    rebuilt = json.loads(asyncio.run(provider._admin(action="rebuild")))
    assert rebuilt["action"] == "rebuild" and rebuilt["is_clean"]


def test_instance_layer_modules_within_line_limit() -> None:
    targets = [
        "components/internal_knowledge/storage/corpus_landing.py",
        "components/internal_knowledge/storage/instance_binder.py",
        "components/internal_knowledge/storage/instance_ingest.py",
        "components/internal_knowledge/storage/vault_layer_api.py",
        "components/internal_knowledge/storage/vault_projection.py",
    ]
    for relative in targets:
        lines = len((REPO_ROOT / relative).read_text(encoding="utf-8").splitlines())
        assert lines <= MAX_FILE_LINES, f"{relative} 行数 {lines} 超过 {MAX_FILE_LINES}"