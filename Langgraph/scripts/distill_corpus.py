# scripts/distill_corpus.py
"""B0 语料蒸馏 + 实例层投料工具（代理可直接调用的确定性落盘工具）。

双通道：
  * 文件通道（--input）：遍历目录/单文件，剥离 Frontmatter 后蒸馏正文
  * 直接文本通道（--text / --text-file）：无源文件场景（对话输出 / 工具 stdout / 粘贴片段）

落盘契约：
  * `--vault` 指定库根时，蒸馏单元按 `line_no` 回到清洗后正文取**逐字行**写入
    `instances/<source_info_id>.jsonl`（I2 铁律：模板永不入实例层），幂等增量；
  * 缺省不落盘，只生成预览件，绝不触碰生产知识库。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from components.corpus_distiller import (
    CandidateLUMiner,
    DistilledUnit,
    MultiSourceCorpusDistiller,
    split_frontmatter,
)
from components.internal_knowledge.storage import corpus_landing, instance_ingest, vault_io

DEFAULT_INPUT = REPO_ROOT.parent / "workspace" / "corpora"
DEFAULT_OUT = REPO_ROOT.parent / "workspace" / "artifacts" / "distill_preview"
SUPPORTED_SUFFIXES = (".md", ".markdown", ".rst", ".txt", ".text", ".log", ".out", ".py", ".sh", ".json")
UNITS_FILE = "units.jsonl"
SUMMARY_FILE = "summary.json"
PREVIEW_FILE = "preview.md"
LANDING_FILE = "landing.json"
WEIGHT_LABELS = {50.0: "标题", 25.0: "告警/提示", 15.0: "因果句", 4.0: "普通句", 1.0: "日志模板"}
INLINE_ID_PREFIX = "inline_"


def _iter_input_files(target: Path) -> List[Path]:
    if target.is_file():
        return [target]
    return sorted(
        p for p in target.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
    )


def _unit_row(unit: DistilledUnit) -> Dict[str, object]:
    row = asdict(unit)
    row["span"] = list(unit.span) if unit.span else None
    return row


def _write_units(path: Path, units: Sequence[DistilledUnit]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for unit in units:
            handle.write(json.dumps(_unit_row(unit), ensure_ascii=False) + "\n")


def _write_preview(path: Path, units: Sequence[DistilledUnit], source_of: Dict[str, str]) -> None:
    grouped: Dict[str, List[DistilledUnit]] = defaultdict(list)
    for unit in units:
        grouped[unit.info_id or "(未落盘)"].append(unit)

    lines: List[str] = ["# 语料蒸馏预览", "", f"- 蒸馏单元总数：{len(units)}", f"- 信息单元数：{len(grouped)}", ""]
    for info_id in sorted(grouped, key=lambda k: (-len(grouped[k]), k)):
        rows = sorted(grouped[info_id], key=lambda u: (u.line_no, -u.weight))
        lines.append(f"## {info_id}")
        if info_id in source_of:
            lines.append(f"source: `{source_of[info_id]}`")
        lines.append("")
        for unit in rows:
            label = WEIGHT_LABELS.get(float(unit.weight), f"w={unit.weight}")
            span = f"[{unit.span[0]},{unit.span[1]})" if unit.span else "-"
            lines.append(
                f"- L{unit.line_no} | {unit.source_kind} | {label}({unit.weight}) | freq={unit.freq} | span={span}"
            )
            lines.append(f"  > {unit.text}")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_summary(
    path: Path,
    units: Sequence[DistilledUnit],
    *,
    input_desc: str,
    info_ids: Sequence[str],
) -> None:
    by_kind = Counter(u.source_kind for u in units)
    by_weight = Counter(float(u.weight) for u in units)
    payload = {
        "input": input_desc,
        "total_units": len(units),
        "distinct_info_ids": len(set(info_ids)),
        "by_source_kind": dict(by_kind),
        "by_weight": {str(k): v for k, v in sorted(by_weight.items())},
        "line_no_anchored": sum(1 for u in units if u.line_no > 0),
        "info_id_bound": sum(1 for u in units if u.info_id),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _resolve_layout(vault_root: str) -> Optional[vault_io.VaultLayout]:
    """解析库根：显式入参优先，缺省不落盘（只出预览，避免误写生产库）"""
    if not (vault_root or "").strip():
        return None
    from components.internal_knowledge.config import resolve_repo_relative_path

    root = resolve_repo_relative_path(vault_root.strip())
    layout = vault_io.VaultLayout(
        root=root,
        frames_dir=root / vault_io.FRAMES_DIR_NAME,
        information_dir=root / vault_io.INFORMATION_DIR_NAME,
        index_path=root / vault_io.FRAME_INDEX_FILENAME,
    )
    layout.ensure_dirs()
    return layout


def _inline_source_id(body: str) -> str:
    """直接文本通道主键：由正文哈希派生，同正文恒同主键（重跑幂等）"""
    digest = hashlib.sha256(body.strip().encode("utf-8")).hexdigest()[:12]
    return f"{INLINE_ID_PREFIX}{digest}"


def _collect_items(args: argparse.Namespace) -> Tuple[List[Tuple[str, str, str, str]], str]:
    """收集待处理语料：返回 [(source_info_id, body, suffix, origin)], 输入描述"""
    items: List[Tuple[str, str, str, str]] = []
    if args.text is not None or args.text_file is not None:
        raw_text = args.text if args.text is not None else Path(args.text_file).read_text(encoding="utf-8")
        source = "inline:text" if args.text is not None else f"file://{Path(args.text_file).name}"
        sid = (args.source_info_id or "").strip() or _inline_source_id(raw_text)
        items.append((sid, raw_text, ".md", source))
        return items, f"direct-text({len(raw_text)} chars)"

    target = Path(args.input).resolve()
    files = _iter_input_files(target)
    explicit = (args.source_info_id or "").strip()
    if explicit and len(files) > 1:
        raise ValueError("--source-info-id 只能配合单个语料文件使用")
    for file_path in files:
        meta, body = split_frontmatter(file_path.read_text(encoding="utf-8"))
        sid = explicit or file_path.stem
        origin = str(meta.get("source") or f"file://{file_path.name}")
        items.append((sid, body, file_path.suffix or ".md", origin))
    return items, f"{target} ({len(files)} files)"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="语料蒸馏 + 实例层投料（DistilledUnit -> JSONL/实例层）")
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="输入目录或单文件（文件通道）")
    parser.add_argument("--text", default=None, help="直接文本内容（直接文本通道，优先于 --input）")
    parser.add_argument("--text-file", default=None, help="直接文本来源文件（按纯文本读入）")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="预览输出目录")
    parser.add_argument("--vault", default="", help="知识库根目录（指定后蒸馏结果落盘到 instances/）")
    parser.add_argument("--source-info-id", default="", help="实例层主键（缺省取文件名去后缀）")
    parser.add_argument("--min-log-freq", type=int, default=1, help="日志模板最小聚合频次")
    parser.add_argument("--top", type=int, default=12, help="控制台预览条数")
    parser.add_argument("--no-preview", action="store_true", help="不生成 preview.md")
    args = parser.parse_args(argv)

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        items, input_desc = _collect_items(args)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[distill] 参数错误: {exc}")
        return 2
    layout = _resolve_layout(args.vault)

    distiller = MultiSourceCorpusDistiller()
    units: List[DistilledUnit] = []
    source_of: Dict[str, str] = {}
    info_ids: List[str] = []
    landing: List[Dict[str, Any]] = []

    for sid, body, suffix, origin in items:
        if not body.strip():
            print(f"[distill] 跳过空正文: {origin}")
            continue
        produced = distiller.distill_text(
            body, suffix=suffix.lower(), min_log_freq=args.min_log_freq, info_id=sid
        )
        units.extend(produced)
        for unit in produced:
            info_ids.append(unit.info_id)
            source_of.setdefault(unit.info_id, origin)
        if layout is not None and produced:
            path, added = instance_ingest.land_distilled_instances(layout, sid, body, produced)
            landing.append({"source_info_id": sid, "landed_records": added, "path": str(path)})
            print(f"[distill] landed      : {sid} -> +{added} 条实例")

    if not units:
        print("[distill] 未产出任何蒸馏单元，请检查输入路径与内容密度")
        return 1

    _write_units(out_dir / UNITS_FILE, units)
    _write_summary(out_dir / SUMMARY_FILE, units, input_desc=input_desc, info_ids=info_ids)
    if not args.no_preview:
        _write_preview(out_dir / PREVIEW_FILE, units, source_of)

    miner = CandidateLUMiner(nlp=distiller.nlp)
    by_kind = Counter(u.source_kind for u in units)
    by_weight = Counter(float(u.weight) for u in units)
    print(f"[distill] input     : {input_desc}")
    print(f"[distill] units     : {len(units)}  info_ids: {len(set(info_ids))}")
    print(f"[distill] by kind   : {dict(by_kind)}")
    print(f"[distill] by weight : {dict(sorted(by_weight.items()))}")
    print(f"[distill] anchored  : line_no={sum(1 for u in units if u.line_no > 0)}/{len(units)}"
          f"  span={sum(1 for u in units if u.span)}  info_id={sum(1 for u in units if u.info_id)}")
    print(f"[distill] output    : {out_dir}")

    if layout is None:
        print("[distill] vault     : 未指定 --vault，仅生成预览，未写入实例层")
    else:
        payload = {"vault": str(layout.root), "sources": landing}
        (out_dir / LANDING_FILE).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[distill] vault     : {layout.root}  落盘 {sum(x['landed_records'] for x in landing)} 条实例")

    print(f"\n[distill] 高权重样本（前 {args.top} 条）:")
    for unit in sorted(units, key=lambda u: (-u.weight, u.info_id, u.line_no))[: args.top]:
        label = WEIGHT_LABELS.get(float(unit.weight), f"w={unit.weight}")
        print(f"  {unit.info_id or '(none)':<24} L{unit.line_no:<4} {label:<6} {unit.text[:56]}")

    candidates = miner.mine(units)
    print(f"\n[distill] 候选词元（weighted_freq>=5）：{len(candidates)}")
    for cand in candidates[: args.top]:
        print(f"  {cand.lu:<28} {cand.category:<16} wf={cand.weighted_freq:<6} {cand.sources}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())