"""基于本地 framenet_v17 冷启动种子框架，并立刻用读侧激活看效果。

用法：
    PYTHONPATH=. python examples/seed_framenet.py                     # 临时库，跑完即删
    PYTHONPATH=. python examples/seed_framenet.py --root ./vault      # 落盘保留
    PYTHONPATH=. python examples/seed_framenet.py --strict-inheritance  # 保留原生继承语义

语料目录默认取仓库内 workspace/resources/nltk_data，可用环境变量 FRAMEVAULT_NLTK_DATA 覆盖。
"""
import argparse
import os
import re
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
    NullFe,
    RelationType,
    TargetLabel,
    make_label,
    units_from_log,
)
from framevault.schemas.enums import NullInstantiation
from framevault.schemas.frame import assert_valid_lu_name

NLTK_DATA_DIR = Path(
    os.environ.get(
        "FRAMEVAULT_NLTK_DATA",
        Path(__file__).resolve().parents[4] / "workspace" / "resources" / "nltk_data",
    )
)

SEED_FRAMES = ("Intentionally_affect", "Abandonment", "Attempt", "Activity_start")
SENTENCE = "the agent abandons the old plan and leaves"

_XML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_FRAME_NAME_RE = re.compile(r"[A-Z][a-zA-Z0-9_]*")
_PATH_UNSAFE = set('/\\:*?"<>|')

SUB_SOURCE_TYPES = {"Inheritance", "Subframe"}


def bind_corpus() -> None:
    """把本地 nltk_data 目录插到搜索路径最前，避免 nltk 去联网找语料。"""
    import nltk

    if not NLTK_DATA_DIR.is_dir():
        raise SystemExit(f"未找到 framenet_v17 语料目录：{NLTK_DATA_DIR}")
    nltk.data.path.insert(0, str(NLTK_DATA_DIR))


def clean_text(raw: str) -> str:
    """清洗 FrameNet 定义里的 XML 标签残留并折叠空白。"""
    return _WHITESPACE_RE.sub(" ", _XML_TAG_RE.sub(" ", raw or "")).strip()


def tier_of(core_type: str) -> FeTier:
    """FrameNet coreType 映射到 framevault 三级 FE。"""
    if (core_type or "").startswith("Core"):
        return FeTier.CORE
    if core_type == "Extra-Thematic":
        return FeTier.EXTRA_THEMATIC
    return FeTier.PERIPHERAL


def valid_lex_unit(lu: str) -> bool:
    """词元要能直接当文件名用，且满足 framevault 词元契约。"""
    if set(lu) & _PATH_UNSAFE:
        return False
    try:
        assert_valid_lu_name(lu)
        return True
    except Exception:
        return False


def native_frame(frame_name: str):
    """取本地 framenet_v17 原生框架对象。"""
    from nltk.corpus import framenet as fn

    return fn.frame_by_name(frame_name)


def closure_parents(frame_name: str, strict: bool) -> tuple:
    """需要先导入的上游框架：strict 只认 Inheritance，否则并入 Subframe 子事件链。"""
    frame = native_frame(frame_name)
    allowed = {"Inheritance"} if strict else SUB_SOURCE_TYPES
    parents = []
    for relation in frame.frameRelations:
        type_name = getattr(getattr(relation, "type", None), "name", "") or ""
        if type_name not in allowed or relation.subFrameName != frame_name:
            continue
        parent = relation.superFrameName
        if parent and _FRAME_NAME_RE.fullmatch(parent):
            parents.append(parent)
    return tuple(dict.fromkeys(parents))


def outgoing_edges(frame_name: str, strict: bool) -> tuple:
    """出边只指向同批导入的上游框架，避免 GATE-4.0 断链。

    strict=True 保留原生 Inherits from 语义（需配套 Core 闭包提升）；
    strict=False 统一降级为 Uses，只校验断链，不触发 GATE-4.1 的 Core 覆盖要求。
    """
    relation_type = RelationType.INHERITS_FROM if strict else RelationType.USES
    return tuple(FrameRelation(relation_type, parent) for parent in closure_parents(frame_name, strict))


def ancestor_core(frame_name: str, chain: frozenset = frozenset()) -> dict:
    """递归收集全部继承祖先的 Core FE；FrameNet 的 Inheritance 不保证子框架已覆盖父框架 Core。"""
    collected = {}
    for parent in closure_parents(frame_name, strict=True):
        if parent in chain:
            continue
        for fe in native_frame(parent).FE.values():
            if tier_of(fe.coreType) is FeTier.CORE:
                collected[fe.name] = clean_text(fe.definition) or fe.name
        collected.update(ancestor_core(parent, chain | {frame_name}))
    return collected


def frame_elements(frame_name: str, strict: bool) -> tuple:
    """原生 FE 直接映射；strict 模式下再把祖先 Core FE 提升为 Core 以满足 GATE-4.1。"""
    frame = native_frame(frame_name)
    tiers = {
        fe.name: (clean_text(fe.definition) or fe.name, tier_of(fe.coreType)) for fe in frame.FE.values()
    }
    if strict:
        for name, definition in ancestor_core(frame_name).items():
            tiers[name] = (tiers.get(name, (definition, FeTier.CORE))[0], FeTier.CORE)
    return tuple(FrameElement(name, definition, tier) for name, (definition, tier) in tiers.items())


def build_frame(frame_name: str, strict: bool = False) -> FrameDefinition:
    """把本地 framenet_v17 原生框架物化成 framevault FrameDefinition（is_seed=True）。"""
    frame = native_frame(frame_name)
    lex_units = tuple(dict.fromkeys(lu.name for lu in frame.lexUnit.values() if valid_lex_unit(lu.name)))
    return FrameDefinition(
        frame_name=frame_name,
        definition=clean_text(frame.definition) or frame_name,
        frame_elements=frame_elements(frame_name, strict),
        lex_units=lex_units,
        relations=outgoing_edges(frame_name, strict),
        is_seed=True,
    )


def seed_loader(frame_name: str):
    """verify_integrity 的懒加载钩子：断链父框架可按需补全骨架（不带关系）。"""
    try:
        return build_frame(frame_name).to_dict()
    except Exception:
        return None


def import_order(frame_names, strict: bool) -> list:
    """展开关系闭包并给出拓扑序：被指向的框架在前，发起出边的框架在后。"""
    ordered = []

    def visit(name: str, chain: frozenset) -> None:
        if name in ordered or name in chain:
            return
        for edge in outgoing_edges(name, strict):
            visit(edge.target_frame, chain | {name})
        ordered.append(name)

    for name in frame_names:
        visit(name, frozenset())
    return ordered


def render_violations(items) -> list:
    """violations 可能是 Violation 对象，也可能是自动复活的框架名（字符串）。"""
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def seed_frames(writer: KnowledgeBaseWriter, strict: bool) -> None:
    """按拓扑序导入：目标框架先落 ACTIVE，发起出边的框架才不会被 GATE-4.0 锁成 DRAFT。"""
    for name in import_order(SEED_FRAMES, strict):
        outcome = writer.submit_frame(build_frame(name, strict))
        tag = "种子" if name in SEED_FRAMES else "祖先"
        print(
            f"[{tag}] {name:24s} state={outcome.frame.state.value:6s} "
            f"core={list(outcome.frame.core_fes)} lu={len(outcome.frame.lex_units)} "
            f"rel={[(r.relation_type.value, r.target_frame) for r in outcome.frame.relations]} "
            f"violations={render_violations(outcome.violations)}"
        )


def text_span(text: str, word: str) -> tuple:
    """定位目标词字符偏移。"""
    start = text.index(word)
    return start, start + len(word)


def annotate_one(writer: KnowledgeBaseWriter, frame_name: str, lu: str, surface: str, fe_spans: dict) -> None:
    """投料一句 + 单目标词标注：未出现的 Core FE 以 CNI 补闭合，门禁全过才翻 Verified。"""
    sid = writer.land_batch(units_from_log([SENTENCE]), source_uri="demo://framenet-seed").source_info_id
    record = writer.batches.read(sid)[0]
    text = record.text_raw
    frame = writer.frames.require(frame_name)
    target = make_label(TargetLabel, text, [text_span(text, surface)], lu)
    labels = tuple(make_label(FeLabel, text, [text_span(text, word)], fe) for fe, word in fe_spans.items())
    nulls = tuple(NullFe(fe, NullInstantiation.CNI) for fe in frame.core_fes if fe not in fe_spans)
    draft = AnnotationDraft(sid, record.line_no, record.sent_idx, target, frame_name, labels, nulls)
    result = writer.annotate(draft)
    print(f"标注: {result.bind_status.value} {result.reject_reason or ''}；CNI 补位: {[n.fe for n in nulls]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="framenet_v17 冷启动种子框架演示")
    parser.add_argument("--root", default=None, help="vault 根目录；缺省用临时目录并在结束时清理")
    parser.add_argument("--strict-inheritance", action="store_true", help="保留原生 Inherits from 语义并做 Core 闭包提升")
    args = parser.parse_args()

    bind_corpus()
    keep = args.root is not None
    root = Path(args.root) if keep else Path(tempfile.mkdtemp(prefix="framevault-fn-"))
    try:
        writer = KnowledgeBaseWriter(root, seed_loader=seed_loader)
        seed_frames(writer, args.strict_inheritance)
        annotate_one(writer, "Abandonment", "abandon.v", "abandons", {"Agent": "the agent", "Theme": "the old plan"})
        print(f"健康检查干净: {writer.verify_integrity().is_clean}；统计: {writer.stats()}")

        reader = KnowledgeBaseReader(root)
        result = reader.activate_prefix(SENTENCE)
        print(f"\n入口框架 = {result.entry_frames}；句柄 = {result.handles}")
        print(reader.render(result))
        print("-- 二阶水合 --")
        print(reader.load_contents(result.handles, max_chars_per_info=160))
        if keep:
            print(f"\nvault 已保留在 {root}")
    finally:
        if not keep:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()