"""写侧：投料、Stage 2 标注门禁、状态锁、黄金集。"""
import unittest

from framevault.errors import FrameLockedError, GateViolationError
from framevault.schemas.enums import BindStatus, FrameState, SourceKind
from framevault.schemas.instance import RawUnit
from framevault.schemas.frame import FrameDefinition, FrameState
from tests import helpers as h


class LandBatchTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)

    def test_lands_units_and_is_idempotent(self):
        first = self.w.land_batch([h.RawUnit(h.LINE, 12), h.RawUnit(h.FAIL, 88)], raw_body="x")
        again = self.w.land_batch([h.RawUnit(h.LINE, 12), h.RawUnit(h.FAIL, 88)], raw_body="x")
        self.assertEqual(first.source_info_id, again.source_info_id)
        self.assertEqual((first.landed, again.skipped, again.landed), (2, 2, 0))
        records = self.w.batches.read(first.source_info_id)
        self.assertEqual([r.bind_status for r in records], [BindStatus.CREATED] * 2)
        self.assertFalse(records[0].target and records[0].frame_name)

    def test_placeholders_go_to_dlq(self):
        report = self.w.land_batch([h.RawUnit("Downloading from <URL>", 12), h.RawUnit(h.LINE, 13)])
        self.assertEqual((report.landed, report.rejected), (1, 1))
        self.assertIn("GATE-0.2", self.w.layout.dlq(report.source_info_id).read_text())

    def test_doc_units_must_be_single_sentence(self):
        units = [h.RawUnit("先旋转球体。再确定中轴线。", 1, 0), h.RawUnit("画师用炭笔勾勒轮廓", 2, 0)]
        report = self.w.land_batch(units, kind=SourceKind.DOC)
        self.assertEqual((report.landed, report.rejected), (1, 1))

    def test_coordinates_must_be_monotonic(self):
        with self.assertRaises(GateViolationError) as ctx:
            self.w.land_batch([h.RawUnit(h.LINE, 12), h.RawUnit(h.FAIL, 11)])
        self.assertEqual(ctx.exception.violations[0].gate_id, "GATE-0.3")


class AnnotateTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)
        self.sid = h.land(self.w, h.LINE, h.FAIL)

    def record(self, line_no, target_text):
        return next(r for r in self.w.batches.read(self.sid)
                    if r.line_no == line_no and r.target and r.target.text == target_text)

    def test_passes_gates_and_becomes_verified(self):
        record = self.w.annotate(h.ok_draft(self.sid))
        self.assertIs(record.bind_status, BindStatus.VERIFIED)
        self.assertEqual(record.schema_version, 1)
        self.assertTrue(all(r.target for r in self.w.batches.read(self.sid) if r.line_no == 12))

    def test_missing_core_fe_is_rejected_with_error_code(self):
        bad = h.draft(self.sid, 12, h.LINE, h.target(h.LINE, "Downloading", "download.v"),
                      "File_download", [h.fe(h.LINE, "from", "Count")])
        record = self.w.annotate(bad)
        self.assertIs(record.bind_status, BindStatus.REJECTED)
        self.assertIn("GATE-2.2", record.reject_reason)

    def test_crossing_spans_are_rejected(self):
        from framevault.schemas.spans import make_label
        labels = [make_label(h.FeLabel, h.LINE, [(16, 30)], "Source"), make_label(h.FeLabel, h.LINE, [(25, 45)], "Count")]
        record = self.w.annotate(h.draft(self.sid, 12, h.LINE, h.target(h.LINE, "Downloading", "download.v"),
                                        "File_download", labels))
        self.assertIs(record.bind_status, BindStatus.REJECTED)
        self.assertIn("GATE-2.3", record.reject_reason)

    def test_dni_must_point_at_verified_earlier_sentence(self):
        text = "Retrying the download of pkg"
        self.w.land_batch([h.RawUnit(text, 7)], source_info_id=self.sid)
        self.w.annotate(h.ok_draft(self.sid))
        self.w.submit_frame(FrameDefinition(
            "Retry_decision", "决定重试一次下载。", (h.element("Decider"), h.element("Attempt")), ("retry.v",),
            state=FrameState.ACTIVE))
        base = dict(labels=[h.fe(text, "the download of pkg", "Attempt")])
        good = h.draft(self.sid, 7, text, h.target(text, "Retrying", "retry.v"), "Retry_decision",
                      nulls=[h.dni("Decider", ref=(12, 0))], **base)
        self.assertIs(self.w.annotate(good).bind_status, BindStatus.VERIFIED)
        unverified = h.draft(self.sid, 7, text, h.target(text, "Retrying", "retry.v"), "Retry_decision",
                             nulls=[h.dni("Decider", ref=(88, 0))], **base)
        self.assertIn("GATE-2.4", self.w.annotate(unverified).reject_reason)
        self_future = h.draft(self.sid, 7, text, h.target(text, "Retrying", "retry.v"), "Retry_decision",
                              nulls=[h.dni("Decider", ref=(7, 0))], **base)
        self.assertIn("GATE-2.4", self.w.annotate(self_future).reject_reason)

    def test_two_targets_on_one_sentence(self):
        text = "Failed to download pkg from https://cdn.example.com: connection refused"
        self.w.land_batch([h.RawUnit(text, 5)], source_info_id=self.sid)
        first = self.w.annotate(h.draft(self.sid, 5, text, h.target(text, "Failed", "fail.v"), "Download_failure",
                                        [h.fe(text, "https://cdn.example.com:", "Target_resource"),
                                         h.fe(text, "connection refused", "Error_reason")]))
        second = self.w.annotate(h.draft(self.sid, 5, text, h.target(text, "download", "download.v"), "File_download",
                                         [h.fe(text, "pkg", "Source")]))
        self.assertEqual({first.bind_status, second.bind_status}, {BindStatus.VERIFIED})
        self.assertEqual(len({first.anno_id, second.anno_id}), 2)
        self.assertEqual(len({r.anno_id for r in self.w.batches.read(self.sid) if r.line_no == 5}), 2)

    def test_resubmitting_same_target_is_idempotent(self):
        first = self.w.annotate(h.ok_draft(self.sid))
        again = self.w.annotate(h.ok_draft(self.sid))
        self.assertEqual(first.anno_id, again.anno_id)
        self.assertEqual(len([r for r in self.w.batches.read(self.sid) if r.line_no == 12]), 1)

    def test_locked_frame_blocks_annotation(self):
        self.w.frames.write(h.download_frame(state=FrameState.MUTATING))
        with self.assertRaises(FrameLockedError):
            self.w.annotate(h.ok_draft(self.sid))


class GoldenTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault(min_golden_for_mutation=1)
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)
        self.sid = h.land(self.w, h.LINE)
        self.record = self.w.annotate(h.ok_draft(self.sid))

    def test_only_verified_can_be_golden(self):
        self.w.mark_golden([self.record.anno_id])
        frame = self.w.frames.require("File_download")
        self.assertEqual(frame.golden_anno_ids, (self.record.anno_id,))
        self.assertTrue(self.w.batches.read(self.sid)[0].is_golden)


if __name__ == "__main__":
    unittest.main()
