"""写侧自迭代：投料切分、候选目标词发现、离线周期；以及健康检查 C1–C5 与自愈。"""
import json
import unittest

from framevault.activation.snapshot import VaultSnapshot
from framevault.gates import check_acyclic, check_coordinates, check_unit
from framevault.integrity import verify_integrity
from framevault.pipeline.cycle import run_cycle
from framevault.pipeline.sources import clean_log_line, units_from_code, units_from_config, units_from_doc, units_from_log
from framevault.pipeline.targeting import sentence_order, suggest_targets
from framevault.schemas.enums import BindStatus, FeTier, FrameState, RelationType, SourceKind
from framevault.schemas.frame import FrameDefinition, FrameRelation
from framevault.schemas.instance import InstanceRecord, RawUnit
from framevault.schemas.spans import make_label
from tests import helpers as h


def instance(text, line_no=1) -> InstanceRecord:
    return InstanceRecord("unit", text, line_no)


class SourceTests(unittest.TestCase):
    def test_log_lines_are_deletion_cleaned_only(self):
        line = "\x1b[32mINFO\x1b[0m 2026-12-27T10:00:00Z Downloading from https://x.y/z"
        units = units_from_log([line, "   ", "plain line"])
        self.assertEqual([u.text for u in units], ["Downloading from https://x.y/z", "plain line"])
        self.assertEqual([u.line_no for u in units], [1, 3])
        self.assertEqual(clean_log_line("no noise here"), "no noise here")

    def test_doc_units_drop_noise_and_carry_position_weight(self):
        doc = "# Build\n\n| a | b |\n|---|---|\nRun the build. Then deploy it!\n```\npip install\n```\n## Errors\nIt failed.\n"
        units = units_from_doc(doc)
        self.assertEqual([u.text for u in units], ["Build", "Run the build.", "Then deploy it!", "Errors", "It failed."])
        self.assertEqual([u.weight for u in units], [50.0, 50.0, 50.0, 25.0, 25.0])
        self.assertEqual([(u.line_no, u.sent_idx) for u in units][1:3], [(5, 0), (5, 1)])

    def test_config_and_code_units(self):
        config = {"a": {"code": "E1", "x": 1, "description": "bad"}, "b": 2}
        self.assertEqual([u.text for u in units_from_config(config)], ["code: E1, description: bad"])
        self.assertEqual([u.text for u in units_from_code('log.error("boom")\nx = 1\nlogger.info("ok")')], ["log: boom", "log: ok"])


class TargetingTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)
        self.w.submit_frame(h.FrameDefinition("Deploying", "部署产物。", (h.element("Agent"),), ("deploy.v", "部署"),
                                              state=FrameState.ACTIVE))
        self.snapshot = VaultSnapshot.load(self.w.layout.root, self.w.config)

    def test_suggests_inflected_and_chinese_targets(self):
        candidates = {c.frame_name: c for c in suggest_targets(self.snapshot, instance("Deploying the artifacts before 部署 completes"))}
        self.assertEqual(set(candidates), {"Deploying"})
        self.assertEqual((candidates["Deploying"].surface, candidates["Deploying"].lu), ("Deploying", "deploy.v"))

    def test_score_orders_candidates_and_needs_threshold(self):
        found = suggest_targets(self.snapshot, instance("download files then deploying"))
        self.assertEqual({c.frame_name for c in found}, {"Deploying", "File_download"})
        self.assertEqual({c.frame_name for c in suggest_targets(self.snapshot, instance("deployment done"))}, set())

    def test_draft_frames_are_never_suggested(self):
        self.w.frames.write(self.w.frames.require("File_download").replace(state=FrameState.DRAFT))
        snapshot = VaultSnapshot.load(self.w.layout.root, self.w.config)
        self.assertEqual(suggest_targets(snapshot, instance(h.LINE)), [])

    def test_sentence_order_is_ascending(self):
        items = [("a", InstanceRecord("1", "x", 9, 1)), ("a", InstanceRecord("2", "y", 3, 2)), ("a", InstanceRecord("3", "z", 3, 1))]
        self.assertEqual([r.anno_id for _, r in sentence_order(items)], ["3", "2", "1"])


class _StubModeler:
    """测试桩：把目标词标到 File_download，Source 取首个 URL 状词段。"""

    def __init__(self, sid, annotate=None, propose_frames=None):
        self.sid = sid
        self._annotate = annotate
        self._propose_frames = propose_frames

    def propose_frames(self, samples):
        return self._propose_frames(samples) if self._propose_frames else []

    def propose_targets(self, record):
        return []

    def annotate(self, record, target, candidates):
        if self._annotate:
            return self._annotate(record, target)
        if target.text != "Downloading":  # 桩只认一个目标词，其余放弃
            return None
        start = record.text_raw.index("https://")
        end = record.text_raw.index(".gz") + 3
        label = make_label(h.FeLabel, record.text_raw, [(start, end)], "Source")
        return h.draft(self.sid, record.line_no, record.text_raw, target, "File_download", [label])


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)
        self.sid = h.land(self.w, h.LINE, h.FAIL)

    def test_without_modeler_reports_pending_work(self):
        self.assertEqual(run_cycle(self.w, None).needs_modeling, 2)
        report = run_cycle(self.w, _StubModeler(self.sid))
        self.assertEqual((report.processed, report.verified, report.rejected), (1, 1, 0))
        self.assertEqual(self.w.batches.read(self.sid)[0].bind_status, BindStatus.VERIFIED)
        self.assertEqual((self.w.stats().units, report.needs_modeling), (1, 2))  # FAIL 行无已知词元，待建模
        self.assertTrue(self.w.verify_integrity().is_clean)

    def test_failing_gates_reject_but_keep_cycle_alive(self):
        def bad(record, target):
            return h.draft(self.sid, record.line_no, record.text_raw, target, "File_download", [])

        report = run_cycle(self.w, _StubModeler(self.sid, annotate=bad))
        self.assertEqual((report.processed, report.verified, report.rejected), (3, 0, 3))  # 三个目标词全部空槽位
        self.assertEqual({r.target.text for r in self.w.batches.read(self.sid) if r.reject_reason}, {"Downloading", "Failed", "download"})

    def test_proposed_frames_are_gated(self):
        w = h.vault()
        self.addCleanup(h.cleanup, w)
        w.land_batch([RawUnit(h.LINE, 1)])
        broken = lambda samples: [FrameDefinition("Broken", "无核心槽位。", (h.element("X", FeTier.PERIPHERAL),))]  # noqa: E731
        report = run_cycle(w, _StubModeler(w.layout.batch_ids()[0], propose_frames=broken))
        self.assertEqual((report.frames_proposed, report.frames_active), (1, 0))
        self.assertEqual(report.violations[0].gate_id, "GATE-1.1")


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)
        self.sid = h.land(self.w, h.LINE)
        self.w.annotate(h.ok_draft(self.sid))

    def rewrite_rows(self, **patch):
        path = self.w.layout.batch(self.sid)
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0].update(patch)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))

    def test_clean_vault(self):
        self.assertTrue(self.w.verify_integrity().is_clean)

    def test_offset_drift_is_caught(self):
        drifted = h.FeLabel(((16, 18),), "https://registry.npmjs.org/pkg.tar.gz", "Source")  # 文本与跨度不符
        self.w.batches.write(self.sid, [self.w.batches.read(self.sid)[0].replace(labels=(drifted,))])
        self.assertIn("C5", [v.gate_id for v in self.w.verify_integrity().violations])

    def test_cross_layer_binding_is_caught(self):
        self.rewrite_rows(lu="ghost.v")
        self.assertIn("C4", [v.gate_id for v in self.w.verify_integrity().violations])

    def test_index_drift_is_healed(self):
        self.w.layout.publish("anno_index.json").unlink()
        report = self.w.verify_integrity()
        self.assertTrue(report.healed and report.is_clean)
        self.assertTrue(self.w.layout.publish("anno_index.json").exists())

    def test_broken_link_without_seed_loader_is_reported(self):
        self.w.frames.write(self.w.frames.require("File_download").replace(
            relations=(FrameRelation(RelationType.INHERITS_FROM, "Translating"),)))
        self.assertIn("GATE-4.0", [v.gate_id for v in self.w.verify_integrity().violations])

    def test_broken_link_is_healed_by_seed_loader(self):
        seed = lambda name: {"frame_name": name, "definition": "d",  # noqa: E731
                            "frame_elements": [{"name": "Content", "definition": "c"}]}
        self.w.frames.write(self.w.frames.require("File_download").replace(
            relations=(FrameRelation(RelationType.INHERITS_FROM, "Translating"),)))
        report = verify_integrity(self.w.layout, self.w.frames, self.w.batches, self.w.config, seed)
        self.assertTrue(report.healed)
        healed = self.w.frames.require("Translating")
        self.assertEqual((healed.state, healed.is_seed), (FrameState.ACTIVE, True))

    def test_orphan_frame_is_reported_after_evidence_loss(self):
        self.w.batches.delete(self.sid)
        report = self.w.rebuild_projections()
        self.assertIn("File_download", report.orphan_frames)

    def test_stale_cache_handle_is_reported(self):
        self.w.batches.delete(self.sid)
        self.assertIn("HANDLE", [v.gate_id for v in verify_integrity(self.w.layout, self.w.frames, self.w.batches, self.w.config).violations])


class GateUnitTests(unittest.TestCase):
    def test_unit_gates(self):
        self.assertEqual(check_unit("画师用炭笔勾勒轮廓。", SourceKind.DOC), [])
        self.assertEqual([v.gate_id for v in check_unit("勾勒。再画。", SourceKind.DOC)], ["GATE-0.1"])
        self.assertEqual([v.gate_id for v in check_unit("## 标题 **加粗**", SourceKind.DOC)], ["GATE-0.2"])
        self.assertEqual(check_unit("failed: connection refused\x1b[0m", SourceKind.LOG)[0].gate_id, "GATE-0.2")
        self.assertEqual(check_coordinates([(1, 0), (1, 1), (3, 0)]), [])
        self.assertTrue(check_coordinates([(2, 0), (1, 0)]))

    def test_cycles_are_detected_per_graph(self):
        base = h.FrameDefinition("A", "a", (h.element("X"),), state=FrameState.ACTIVE)
        child = base.replace(frame_name="B", relations=(FrameRelation(RelationType.INHERITS_FROM, "A"),))
        self.assertEqual(check_acyclic({"A": base, "B": child}), [])
        looped = base.replace(relations=(FrameRelation(RelationType.PRECEDES, "B"),))
        self.assertEqual(check_acyclic({"A": looped, "B": child}), [])  # 单向 Precedes 不成环
        sub = child.replace(relations=(FrameRelation(RelationType.SUBFRAME_OF, "A"), FrameRelation(RelationType.PRECEDES, "A")))
        self.assertEqual([v.gate_id for v in check_acyclic({"A": looped, "B": sub})], ["GATE-4.2"])


if __name__ == "__main__":
    unittest.main()
