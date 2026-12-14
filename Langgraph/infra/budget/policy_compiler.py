# /infra/budget/policy_compiler.py
"""D11 离线回编译：把 20_wiki 结构化预算卡折叠为 budget_policy.json 冷启动种子。

为什么需要：level_2 种子是"冷启动兜底"，但种子不该手工维护。当 wiki 预算卡积累到足够样本
并通过门禁后，本模块把卡面数值回编译成 JSON，使冷启动初值始终跟随权威卡演进。

设计约束：
1. 只读：仅读取三阶段预算卡，绝不写 wiki（写权在反思 agent与审核通道）。
2. 确定性：按白名单任务类型 + 复杂度序穷举 artifact_id，不做模糊匹配或猜测。
3. 门禁一致：与 level_0 / level_1 共用同一门禁阈值，未过门禁的卡不进入种子。
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from infra.budget.keys import COMPLEXITY_ORDER, budget_card_artifact_id
from infra.budget.sources.wiki_card import DEFAULT_LAYER, DEFAULT_STAGES, parse_budget_card

logger = logging.getLogger(__name__)

_BUDGET_FIELDS: tuple[str, ...] = ("max_rounds", "max_step_relays", "max_replans", "max_concurrency")


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _float_or(value: Any, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _read_entry(
    root: Path,
    task_type: str,
    complexity: str,
    *,
    stages: Sequence[str],
    layer: str,
    min_confidence: float,
    min_sample_size: int,
) -> Optional[Dict[str, Any]]:
    """按成熟度优先级取首张过门禁的卡，折算为一条种子条目"""
    artifact_id = budget_card_artifact_id(task_type, complexity)
    for stage in stages:
        path = root / stage / layer / f"{artifact_id}.md"
        if not path.is_file():
            continue
        try:
            fields = parse_budget_card(path.read_text(encoding="utf-8"))
        except OSError as exc:
            logger.warning("[PolicyCompiler] 读取预算卡失败 %s: %s", path, exc)
            continue

        values = {name: _int_or_none(fields.get(name)) for name in _BUDGET_FIELDS}
        if all(value is None for value in values.values()):
            continue

        confidence = _float_or(fields.get("confidence"), 0.0)
        sample_size = _int_or_none(fields.get("sample_size")) or 0
        if confidence < min_confidence or sample_size < min_sample_size:
            logger.info(
                "[PolicyCompiler] 卡 %s/%s 未过门禁 (confidence=%.2f, sample_size=%d)，跳过",
                stage,
                artifact_id,
                confidence,
                sample_size,
            )
            continue

        entry: Dict[str, Any] = {"task_type": task_type, "complexity": complexity}
        entry.update({name: value for name, value in values.items() if value is not None})
        entry.update(
            {
                "confidence": round(confidence, 2),
                "sample_size": sample_size,
                "card_id": artifact_id,
                "source_stage": stage,
            }
        )
        version = str(fields.get("policy_version") or "").strip()
        if version:
            entry["policy_version"] = version
        return entry
    return None


def compile_policy(
    vault_root: str | Path,
    task_types: Iterable[str],
    *,
    stages: Sequence[str] = DEFAULT_STAGES,
    layer: str = DEFAULT_LAYER,
    min_confidence: float = 0.7,
    min_sample_size: int = 20,
    policy_version: str = "v1",
) -> Dict[str, Any]:
    """把 wiki 预算卡回编译为种子载荷（entries 与 level_2 读取契约完全同构）"""
    root = Path(vault_root).expanduser()
    entries: List[Dict[str, Any]] = []
    for task_type in sorted({str(t).strip() for t in task_types if str(t).strip()}):
        for complexity in COMPLEXITY_ORDER:
            entry = _read_entry(
                root,
                task_type,
                complexity,
                stages=stages,
                layer=layer,
                min_confidence=min_confidence,
                min_sample_size=min_sample_size,
            )
            if entry is not None:
                entries.append(entry)

    return {
        "policy_version": policy_version,
        "generated_from": {
            "vault_root": str(root),
            "stages": list(stages),
            "layer": layer,
            "min_confidence": min_confidence,
            "min_sample_size": min_sample_size,
        },
        "entries": entries,
    }


def write_policy(payload: Dict[str, Any], output_path: str | Path) -> Path:
    """落盘种子文件（UTF-8、2 空格缩进、末尾换行）"""
    target = Path(output_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="把 wiki 预算卡回编译为冷启动种子 JSON（D11）")
    parser.add_argument("--vault-root", required=True, help="20_wiki 根目录")
    parser.add_argument("--catalog", required=True, help="task_type_catalog.json 路径（读取 types 键）")
    parser.add_argument("--output", required=True, help="输出的 budget_policy.json 路径")
    parser.add_argument("--policy-version", default="v1")
    parser.add_argument("--min-confidence", type=float, default=0.7)
    parser.add_argument("--min-sample-size", type=int, default=20)
    parser.add_argument("--stages", default=",".join(DEFAULT_STAGES))
    parser.add_argument("--layer", default=DEFAULT_LAYER)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    catalog_payload = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    task_types = sorted(str(key) for key in (catalog_payload.get("types") or {}))
    stages = tuple(part.strip() for part in str(args.stages).split(",") if part.strip())

    payload = compile_policy(
        args.vault_root,
        task_types,
        stages=stages,
        layer=args.layer,
        min_confidence=args.min_confidence,
        min_sample_size=args.min_sample_size,
        policy_version=args.policy_version,
    )
    write_policy(payload, args.output)
    print(f"已回编译 {len(payload['entries'])} 条预算种子 -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())