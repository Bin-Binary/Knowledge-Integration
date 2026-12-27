"""可运行的最小示例：离线写入 ➔ 健康检查 ➔ 在线读取。与 README 的快速开始保持一致。"""
import shutil
import tempfile
from pathlib import Path

from framevault import (
    AnnotationDraft,
    FeLabel,
    FeTier,
    FrameDefinition,
    FrameElement,
    FrameRelation,
    KnowledgeBaseReader,
    KnowledgeBaseWriter,
    RelationType,
    SourceKind,
    TargetLabel,
    make_label,
    units_from_doc,
    units_from_log,
)

LOG_LINES = [
    "\x1b[32mINFO\x1b[0m 2026-12-27T10:00:00Z Downloading from https://registry.npmjs.org/pkg.tar.gz",
    "2026-12-27T10:00:01Z Downloading from https://registry.npmjs.org/util.tar.gz",
]
DOC = "# 部署\n\n下载依赖后执行构建。\n"


def submit_frames(writer: KnowledgeBaseWriter) -> None:
    """Stage 1：定义契约。关系为出边，内聚于起点框架。"""
    scenario = FrameDefinition("Download_attempt", "一次完整下载尝试的场景枢纽。", (FrameElement("Attempt", "一次尝试"),))
    download = FrameDefinition(
        "File_download", "从远程源获取文件的正常下载流程。",
        (FrameElement("Source", "下载文件的远程源地址。"), FrameElement("Count", "文件数量。", FeTier.PERIPHERAL)),
        ("download.v", "下载"),
        (FrameRelation(RelationType.SUBFRAME_OF, "Download_attempt"),),
    )
    for frame in (scenario, download):
        outcome = writer.submit_frame(frame)
        assert outcome.active, outcome.violations


def annotate_logs(writer: KnowledgeBaseWriter) -> None:
    """Stage 0 投料 + Stage 2 标注：目标词绑定与槽位标注，闸门通过后翻 Verified。"""
    sid = writer.land_batch(units_from_log(LOG_LINES), source_uri="s3://build.log", raw_body="\n".join(LOG_LINES)).source_info_id
    for record in writer.batches.read(sid):
        text = record.text_raw
        start = text.index("Downloading")
        target = make_label(TargetLabel, text, [(start, start + len("Downloading"))], "download.v")
        url_start, url_end = text.index("https://"), text.index(".tar.gz") + len(".tar.gz")
        source = make_label(FeLabel, text, [(url_start, url_end)], "Source")
        result = writer.annotate(AnnotationDraft(sid, record.line_no, 0, target, "File_download", (source,)))
        assert result.bind_status.value == "Verified", result.reject_reason


def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="framevault-demo-"))
    try:
        writer = KnowledgeBaseWriter(root)
        submit_frames(writer)
        annotate_logs(writer)
        writer.land_batch(units_from_doc(DOC), kind=SourceKind.DOC, source_uri="docs/deploy.md", raw_body=DOC)
        print(f"健康检查干净: {writer.verify_integrity().is_clean}；统计: {writer.stats()}")

        reader = KnowledgeBaseReader(root)
        result = reader.activate_prefix("帮我下载依赖并 download")
        print(reader.render(result))
        print(reader.load_contents(result.handles, max_chars_per_info=160))
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
