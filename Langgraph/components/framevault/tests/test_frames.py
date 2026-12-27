"""场景层：新建/更新/删除、事务回填与黄金回归、投影重建。"""
import unittest

from framevault.errors import FrameInUseError, FrameLockedError, InsufficientGoldenError
from framevault.integrity import read_lex_unit
from framevault.projections import fold_template
from framevault.schemas.enums import BindStatus, DeletePolicy, FeTier, FrameState, RelationType
from framevault.schemas.frame import FrameRelation
from framevault.storage.frame_ops import deprecate_frame, delete_frame, submit_frame
from framevault.storage.transactions import mutate_frame
from tests import helpers as h

ADD_AGENT = lambda f: f.replace(frame_elements=f.frame_elements + (h.element("Agent"),))  # noqa: E731


class SubmitTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)

    def test_broken_link_keeps_frame_in_draft(self):
        outcome = submit_frame(self.w, h.download_frame())
        self.assertFalse(outcome.active)
        self.assertEqual(outcome.frame.state, FrameState.DRAFT)
        self.assertEqual(outcome.violations[0].gate_id, "GATE-4.0")
        self.assertFalse(read_lex_unit(self.w.layout, "download.v"))

    def test_draft_revives_when_linked_frame_lands(self):
        submit_frame(self.w, h.download_frame())
        self.assertTrue(submit_frame(self.w, h.scenario_frame()).active)
        self.assertTrue(submit_frame(self.w, h.failure_frame()).active)
        self.assertEqual(self.w.frames.require("File_download").state, FrameState.ACTIVE)

    def test_inheritance_must_cover_parent_core(self):
        h.seed(self.w)
        child = h.FrameDefinition("Quick_download", "快速下载。", (h.element("Speed"),), ("download.v",),
                                   (h.FrameRelation(RelationType.INHERITS_FROM, "File_download"),))
        outcome = submit_frame(self.w, child)
        self.assertEqual(outcome.violations[0].gate_id, "GATE-4.1")

    def test_precedes_needs_common_parent(self):
        h.seed(self.w)
        loner = h.FrameDefinition("Cache_cleanup", "清理缓存。", (h.element("Cache"),), ("cleanup.v",),
                                  (h.FrameRelation(RelationType.PRECEDES, "File_download"),))
        self.assertEqual(submit_frame(self.w, loner).violations[0].gate_id, "GATE-4.2")

    def test_enrichment_locks_structure(self):
        h.seed(self.w)
        with self.assertRaises(ValueError):
            submit_frame(self.w, h.download_frame(frame_elements=(h.element("Other"),)))
        outcome = submit_frame(self.w, h.download_frame(lex_units=("fetch.v",), relations=()))
        self.assertTrue(outcome.active)
        frame = self.w.frames.require("File_download")
        self.assertEqual(frame.lex_units, ("download.v", "下载", "fetch.v"))
        self.assertEqual(len(frame.relations), 2)

    def test_core_set_must_only_reference_core(self):
        bad = h.FrameDefinition("Travel", "出行。", (h.element("Path"), h.element("Speed", FeTier.PERIPHERAL)), core_sets=(("Path", "Speed"),))
        self.assertEqual(submit_frame(self.w, bad).violations[0].gate_id, "GATE-1.3")

    def test_duplicate_lu_is_rejected(self):
        bad = h.download_frame(lex_units=("download.v", "download.v"), relations=())
        self.assertIn("GATE-1.2", [v.gate_id for v in submit_frame(self.w, bad).violations])


class MutationTests(unittest.TestCase):
    def prepared(self, **overrides):
        w = h.vault(min_golden_for_mutation=1, **overrides)
        self.addCleanup(h.cleanup, w)
        h.seed(w)
        sid = h.land(w, h.LINE)
        w.mark_golden([w.annotate(h.ok_draft(sid)).anno_id])
        return w, sid

    def test_commits_and_backfills_new_core_fe(self):
        w, sid = self.prepared()
        report = mutate_frame(w, "File_download", ADD_AGENT)
        self.assertTrue(report.committed, report.violations)
        frame = w.frames.require("File_download")
        self.assertEqual((frame.state, frame.schema_version), (FrameState.ACTIVE, 2))
        stored = w.batches.read(sid)[0]
        self.assertEqual((stored.bind_status, stored.schema_version), (BindStatus.VERIFIED, 2))
        self.assertEqual([n.fe for n in stored.nulls], ["Agent"])

    def test_strict_policy_rolls_back_on_golden_regression(self):
        w, sid = self.prepared(mutation_backfill="strict")
        report = mutate_frame(w, "File_download", ADD_AGENT)
        self.assertTrue(report.rolled_back)
        self.assertEqual([v.gate_id for v in report.violations], ["GATE-4.4", "GATE-4.4"])
        self.assertEqual(w.frames.require("File_download").schema_version, 1)
        self.assertEqual(w.batches.read(sid)[0].schema_version, 1)
        self.assertEqual(len(list((w.test_root / ".snapshots").glob("*.json"))), 1)

    def test_schema_violation_rolls_back_and_releases_lock(self):
        w, _ = self.prepared()
        report = mutate_frame(w, "File_download", lambda f: f.replace(frame_elements=()))
        self.assertEqual([v.gate_id for v in report.violations], ["GATE-1.1"])
        self.assertEqual(w.frames.require("File_download").state, FrameState.ACTIVE)

    def test_crash_inside_mutator_restores_snapshot(self):
        w, sid = self.prepared()
        with self.assertRaises(RuntimeError):
            mutate_frame(w, "File_download", _boom)
        self.assertEqual(w.frames.require("File_download").state, FrameState.ACTIVE)
        self.assertEqual(w.batches.read(sid)[0].schema_version, 1)

    def test_insufficient_golden_blocks_mutation(self):
        w = h.vault()
        self.addCleanup(h.cleanup, w)
        h.seed(w)
        with self.assertRaises(InsufficientGoldenError):
            mutate_frame(w, "File_download", ADD_AGENT)

    def test_locked_frame_rejects_mutation(self):
        w, _ = self.prepared()
        w.frames.write(w.frames.require("File_download").replace(state=FrameState.MUTATING))
        with self.assertRaises(FrameLockedError):
            mutate_frame(w, "File_download", ADD_AGENT)


def _boom(frame):
    raise RuntimeError("mutator crashed")


class DeleteTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)

    def test_restrict_blocks_when_referenced(self):
        with self.assertRaises(FrameInUseError) as ctx:
            delete_frame(self.w, "Download_attempt")
        self.assertEqual(ctx.exception.upstream, ["Download_failure", "File_download"])

    def test_prune_edges_rewrites_upstream(self):
        touched = delete_frame(self.w, "Download_attempt", DeletePolicy.PRUNE_EDGES)
        self.assertEqual(touched, ["Download_failure", "File_download"])
        self.assertFalse((self.w.test_root / "frames" / "Download_attempt.json").exists())
        self.assertEqual(self.w.frames.require("File_download").relations, ())
        self.assertTrue(self.w.verify_integrity().is_clean)

    def test_deleting_leaf_unbinds_its_instances(self):
        from framevault.schemas.instance import RawUnit
        sid = self.w.land_batch([RawUnit(h.LINE, 12), RawUnit(h.FAIL, 88)]).source_info_id
        self.w.annotate(h.ok_draft(sid))
        self.w.annotate(h.fail_draft(sid, 88))
        delete_frame(self.w, "File_download")
        statuses = sorted((r.line_no, r.bind_status) for r in self.w.batches.read(sid))
        self.assertEqual(statuses, [(12, BindStatus.CREATED), (88, BindStatus.VERIFIED)])
        self.assertTrue(self.w.verify_integrity().is_clean)

    def test_deprecate_hides_but_keeps_evidence(self):
        sid = h.land(self.w, h.LINE)
        self.w.annotate(h.ok_draft(sid))
        self.assertEqual(deprecate_frame(self.w, "File_download").state, FrameState.DEPRECATED)
        self.assertEqual(self.w.batches.read(sid)[0].bind_status, BindStatus.VERIFIED)


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.w = h.vault()
        self.addCleanup(h.cleanup, self.w)
        h.seed(self.w)
        self.sid = h.land(self.w, h.LINE)
        self.w.annotate(h.ok_draft(self.sid))

    def test_lex_unit_is_projection_of_instances(self):
        unit = read_lex_unit(self.w.layout, "download.v")
        self.assertEqual(unit.derived_from, "instances")
        self.assertEqual([b.frame_name for b in unit.bound_frames], ["File_download"])
        self.assertEqual(unit.bound_frames[0].total_annotated, 1)
        self.assertIn("<URL>", unit.annotations[0].text)
        self.assertEqual(unit.annotations[0].labels[0].value, h.URL)

    def test_placeholders_never_reach_instance_layer(self):
        record = self.w.batches.read(self.sid)[0]
        self.assertNotIn("<", record.text_raw)
        self.assertNotIn("https", fold_template(record)[0])

    def test_representative_cap(self):
        for i in range(3):
            h.land(self.w, h.LINE, line_start=30 + 2 * i)
            self.w.annotate(h.ok_draft(self.sid, line_no=30 + 2 * i))
        self.w.rebuild_projections()
        self.assertEqual(len(read_lex_unit(self.w.layout, "download.v").annotations), 4)
        self.assertEqual(read_lex_unit(self.w.layout, "download.v").bound_frames[0].total_annotated, 4)


if __name__ == "__main__":
    unittest.main()
