"""读侧：确定性激活、四步收敛、向量兜底、惰性水合、谱系与注册表。"""
import importlib.util
import unittest

from framevault.activation.engine import KnowledgeBaseReader
from framevault.activation.lemmatizer import RuleLemmatizer, resolve_lemmatizer
from framevault.activation.normalizer import split_identifier
from framevault.config import EngineConfig, patched
from framevault.schemas.enums import FrameState, RelationType
from framevault.schemas.frame import FrameDefinition, FrameRelation
from framevault.storage.frame_ops import deprecate_frame, submit_frame
from tests import helpers as h

ALIAS = {"重构": "refactor", "k8s": "kubernetes"}


def refactoring() -> FrameDefinition:
    return FrameDefinition(
        "Code_refactoring", "在保持外部行为不变的前提下对代码做等价转换。",
        (h.element("Translator"), h.element("Source"), h.element("Target_representation")),
        ("refactor.v", "重构", "结构调整"),
        (FrameRelation(RelationType.INHERITS_FROM, "Translating"),), state=FrameState.ACTIVE,
    )


def translating() -> FrameDefinition:
    return FrameDefinition("Translating", "把内容从一种表示转换为另一种。", (h.element("Translator"), h.element("Source")),
                           ("translate.v", "翻译"), state=FrameState.ACTIVE)


def parsing() -> FrameDefinition:
    return FrameDefinition("Code_parsing", "把文本解析为结构。", (h.element("Parser"),), ("parse.v", "解析", "ast.n"),
                           state=FrameState.ACTIVE)


def serializing() -> FrameDefinition:
    return FrameDefinition("Data_serialization", "把结构编码为可存储形态。", (h.element("Encoder"),), ("serialize.v", "schema.n"),
                           state=FrameState.ACTIVE)


def file_system() -> FrameDefinition:
    return FrameDefinition("File_system", "文件与目录操作。", (h.element("Path"),), ("file.n",), state=FrameState.ACTIVE)


class ReaderCase(unittest.TestCase):
    def setUp(self):
        self.w = h.vault(alias_map=ALIAS, lemmatizer="rule")
        self.addCleanup(h.cleanup, self.w)
        for builder in (translating, refactoring, parsing, serializing, file_system):
            outcome = submit_frame(self.w, builder())
            self.assertTrue(outcome.active, outcome.violations)
        h.seed(self.w)
        self.reader = KnowledgeBaseReader(self.w.test_root, patched(EngineConfig(), alias_map=ALIAS, lemmatizer="rule"))

    def activate(self, query, **kw):
        return self.reader.activate_prefix(query, **kw)

    def test_bilingual_resonance_and_tail_pruning(self):
        result = self.activate("帮我重构这个模块，做一下 refactor in this file")
        self.assertEqual(result.entry_frames, ("Code_refactoring",))
        self.assertEqual(result.frames[0].score, 2.3)  # 中文精确 1.0 + 英文精确 1.0 + 双轨共振 0.3
        self.assertNotIn("File_system", [f.frame_name for f in result.frames])  # 1.0 < 2.2 * 0.65 被剪枝

    def test_parent_absorbed_but_still_diffused(self):
        result = self.activate("refactor 这段代码并翻译成英文")
        self.assertEqual(result.entry_frames, ("Code_refactoring",))
        self.assertEqual(result.frames[0].score, 1.5)  # 子 1.0 + 吞并父框架 Translating 的 1.0 * 0.5
        self.assertEqual([f.frame_name for f in result.frames], ["Code_refactoring", "Translating"])

    def test_multi_intent_keeps_parallel_entries(self):
        result = self.activate("把 Python AST 翻译成 JSON Schema")
        self.assertEqual(set(result.entry_frames), {"Code_parsing", "Translating", "Data_serialization"})

    def test_lemma_match_via_rule_lemmatizer(self):
        result = self.activate("refactored the downloader")
        self.assertEqual(set(result.entry_frames), {"Code_refactoring", "File_download"})
        self.assertTrue(all(f.score == 0.9 for f in result.frames[:2]))

    def test_cjk_exact_match_without_alias(self):
        frame = FrameDefinition("Circuit_breaker", "熔断器。", (h.element("Breaker"),), ("熔断降级",), state=FrameState.ACTIVE)
        submit_frame(self.w, frame)
        self.reader.reload()
        self.assertEqual(self.activate("排查服务雪崩时的熔断降级链路").entry_frames, ("Circuit_breaker",))

    def test_unrelated_query_is_silent(self):
        result = self.activate("今天下午三点帮我订一杯美式咖啡")
        self.assertTrue(result.empty and not result.entry_frames)
        self.assertIn("空激活", self.reader.render(result))

    def test_vector_fallback_when_deterministic_misses(self):
        class FakeIndex:
            def similar(self, query):
                return [("Download_attempt", 0.8)] if "雪崩" in query else [("Download_attempt", 0.3)]

        self.reader._vector = FakeIndex()
        result = self.activate("排查服务雪崩时的熔断降级链路")
        self.assertEqual(result.entry_frames, ("Download_attempt",))
        self.assertTrue(result.via_vector)
        self.assertTrue(self.activate("今天下午三点").empty)  # 向量也不达标：空激活，零污染
        self.assertFalse(self.activate("downloading").via_vector)  # 确定性命中时不走向量

    def test_draft_and_locked_frames_are_invisible(self):
        draft = h.FrameDefinition("Cache_warming", "预热缓存。", (h.element("Cache"),), ("warm.v",))
        submit_frame(self.w, draft)  # 无关系，应直接 ACTIVE
        outcome = submit_frame(self.w, draft.replace(frame_name="Cache_cooling", lex_units=("cool.v",),
                                                     relations=(FrameRelation(RelationType.INHERITS_FROM, "Ghost"),)))
        self.assertEqual(outcome.frame.state, FrameState.DRAFT)
        self.reader.reload()
        self.assertTrue(self.activate("cool the cache").empty)
        self.assertEqual(set(self.activate("cool the cache", include_draft=True).entry_frames), {"Cache_cooling"})
        self.w.frames.write(h.download_frame(state=FrameState.BACKFILLING))
        self.reader.reload()
        self.assertNotIn("File_download", self.activate("downloading").entry_frames)

    def test_hydration_lists_verbatim_lines_and_missing_handles(self):
        sid = h.land(self.w, h.LINE, h.FAIL)
        self.w.annotate(h.ok_draft(sid))
        self.reader.reload()
        result = self.activate("downloading")
        self.assertEqual(result.entry_frames, ("File_download",))
        text = self.reader.load_contents(result.handles)
        self.assertIn(f"[Verified|v1|File_download] {h.LINE}", text)
        self.assertIn(f"[Created|v-|-] {h.FAIL}", text)
        self.assertNotIn("<URL>", text)  # 占位符只存在于链接层投影
        self.assertIn("[NOT_FOUND] info_missing", self.reader.load_contents(["info_missing"]))
        self.assertNotIn("已截断", self.reader.load_contents([sid], max_chars_per_info=10_000))
        self.assertIn("已截断", self.reader.load_contents([sid], max_chars_per_info=5))

    def test_topology_and_catalog(self):
        view = self.reader.inspect_frame("Download_attempt")
        self.assertEqual(sorted(src for _, src in view.upstream), ["Download_failure", "File_download"])
        self.assertEqual([t for _, t in view.downstream], [])
        self.assertEqual([s.frame_name for s in self.reader.search_catalog("下载")], ["Download_attempt", "Download_failure", "File_download"])
        with self.assertRaises(ValueError):
            self.reader.inspect_frame("File_download", direction="sideways")

    def test_reload_is_copy_on_write(self):
        stale = self.reader.snapshot
        deprecate_frame(self.w, "File_download")
        self.assertIn("File_download", self.activate("downloading").entry_frames)
        self.reader.reload()
        self.assertNotIn("File_download", self.activate("downloading").entry_frames)
        self.assertIn("File_download", stale.visible())


class NormalizerTests(unittest.TestCase):
    def test_identifier_splitting(self):
        self.assertEqual(split_identifier("AuthMiddleware / frame_index"), ("auth", "middleware", "frame", "index"))
        self.assertEqual(split_identifier("HTTPServer3"), ("http", "server3"))

    def test_lemmatizer_resolution_is_explicit(self):
        self.assertIsInstance(resolve_lemmatizer("auto"), RuleLemmatizer) if not _has_nltk() else None
        self.assertIsInstance(resolve_lemmatizer("rule"), RuleLemmatizer)
        self.assertEqual(resolve_lemmatizer("none").lemmas("Refactored"), ("refactored",))

    def test_rule_lemmatizer_variants(self):
        self.assertIn("refactor", RuleLemmatizer().lemmas("refactored"))
        self.assertIn("download", RuleLemmatizer().lemmas("downloading"))


def _has_nltk():
    return importlib.util.find_spec("nltk") is not None
