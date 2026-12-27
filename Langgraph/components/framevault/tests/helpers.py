"""测试夹具：临时 vault、示例框架与标注构造器。"""
import shutil
import tempfile
from pathlib import Path

from framevault.config import EngineConfig, patched
from framevault.schemas.enums import FeTier, FrameState, NullInstantiation, RelationType
from framevault.schemas.frame import FrameDefinition, FrameElement, FrameRelation
from framevault.schemas.instance import AnnotationDraft, NullFe, RawUnit
from framevault.schemas.spans import FeLabel, SpanLabel, TargetLabel, make_label
from framevault.writer import KnowledgeBaseWriter

LINE = "Downloading from https://registry.npmjs.org/pkg.tar.gz"
FAIL = "Failed to download https://cdn.example.com/a.tgz: connection refused"
URL = "https://registry.npmjs.org/pkg.tar.gz"


def vault(**overrides) -> KnowledgeBaseWriter:
    root = Path(tempfile.mkdtemp(prefix="framevault-"))
    writer = KnowledgeBaseWriter(root, patched(EngineConfig(), **overrides))
    writer.test_root = root
    return writer


def element(name, tier=FeTier.CORE) -> FrameElement:
    return FrameElement(name, f"{name} 的定义", tier)


def download_frame(**changes) -> FrameDefinition:
    frame = FrameDefinition(
        "File_download", "从远程源获取文件的正常下载流程。",
        (element("Source"), element("Count", FeTier.PERIPHERAL)),
        ("download.v", "下载"),
        (FrameRelation(RelationType.SUBFRAME_OF, "Download_attempt"),
         FrameRelation(RelationType.PRECEDES, "Download_failure")),
        state=FrameState.ACTIVE,
    )
    return frame.replace(**changes) if changes else frame


def failure_frame(**changes) -> FrameDefinition:
    """失败帧的真正触发词是 fail.v，而非 download.v。"""
    frame = FrameDefinition(
        "Download_failure", "下载时发生中断或拒绝连接。",
        (element("Target_resource"), element("Error_reason")),
        ("fail.v",),
        (FrameRelation(RelationType.SUBFRAME_OF, "Download_attempt"),),
        state=FrameState.ACTIVE,
    )
    return frame.replace(**changes) if changes else frame


def scenario_frame() -> FrameDefinition:
    return FrameDefinition(
        "Download_attempt", "一次完整下载尝试的场景枢纽。", (element("Attempt"),),
        state=FrameState.ACTIVE,
    )


def seed(w: KnowledgeBaseWriter) -> None:
    for builder in (scenario_frame, failure_frame, download_frame):
        outcome = w.submit_frame(builder())
        assert not outcome.violations, outcome.violations


def land(w: KnowledgeBaseWriter, *lines, line_start=12) -> str:
    units = [RawUnit(text, line_start + i) for i, text in enumerate(lines)]
    return w.land_batch(units, source_uri="s3://build.log", raw_body="noisy raw").source_info_id


def _label(cls, text, surface, tag) -> SpanLabel:
    start = text.index(surface)
    return make_label(cls, text, [(start, start + len(surface))], tag)


def target(text, surface, lu) -> TargetLabel:
    return _label(TargetLabel, text, surface, lu)


def fe(text, surface, name) -> FeLabel:
    return _label(FeLabel, text, surface, name)


def draft(sid, line_no, text, target_label, frame_name, labels=(), nulls=(), sent_idx=0) -> AnnotationDraft:
    return AnnotationDraft(sid, line_no, sent_idx, target_label, frame_name, tuple(labels), tuple(nulls))


def ok_draft(sid, text=LINE, line_no=12, **kw) -> AnnotationDraft:
    return draft(sid, line_no, text, target(text, "Downloading", "download.v"), "File_download",
                 [fe(text, URL, "Source")], **kw)


def fail_draft(sid, line_no, text=FAIL, **kw) -> AnnotationDraft:
    return draft(sid, line_no, text, target(text, "Failed", "fail.v"), "Download_failure",
                 [fe(text, "https://cdn.example.com/a.tgz", "Target_resource"), fe(text, "connection refused", "Error_reason")], **kw)


def cni(name="Agent") -> NullFe:
    return NullFe(name, NullInstantiation.CNI)


def dni(name="Attempt", ref=(12, 0)) -> NullFe:
    return NullFe(name, NullInstantiation.DNI, ref)


def ini(name="Agent") -> NullFe:
    return NullFe(name, NullInstantiation.INI)


def cleanup(w: KnowledgeBaseWriter) -> None:
    shutil.rmtree(w.test_root, ignore_errors=True)
