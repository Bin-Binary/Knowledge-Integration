# components/reflection/budget_miner.py
"""预算挖掘纯函数（D5 / D11）：数值快照 -> 下一版预算卡候选。

设计原则：
1. 零 LLM 自由度：候选值全部由确定性算术推导，模型不参与数值裁决（D7）。
2. 最小够用且不倒缩：触顶时追加余量；候选轮次永不低于现行配额（R6 保护）。
3. 样本量加权：单次抖动不会直接改写卡面，随样本累积逐步收敛。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from infra.budget.keys import budget_card_artifact_id, normalize_task_type_key

if TYPE_CHECKING:  # 仅类型期依赖，避免运行期循环导入
    from infra.budget.resolution import BudgetCard
    from schemas.planning_events import BudgetUsageTrace

_ROUNDS_MARGIN_RATIO = 0.2
_RELAYS_BUFFER = 1
_REPLANS_BUFFER = 1
_CONCURRENCY_FLOOR = 1
_CONFIDENCE_BASE = 0.55
_CONFIDENCE_STEP = 0.02
_CONFIDENCE_CAP = 0.95
_VERSION_SEPARATOR = "."


@dataclass(frozen=True)
class BudgetCardDraft:
    """待落盘的预算卡候选（front-matter 契约与 level_0 解析入口完全同构）"""

    artifact_id: str
    task_type: str
    complexity: str
    max_worker_rounds: int
    max_step_relays: int
    max_replans: int
    max_concurrency: int
    confidence: float
    sample_size: int
    policy_version: str


def _tighten(observed: int, current: int, buffer: int) -> int:
    """最小够用原则：未触顶则收紧到实际用量，触顶则追加余量（永不欠预算）"""
    observed = max(0, int(observed))
    current = int(current)
    target = observed + max(0, int(buffer))
    if current <= 0:
        return max(target, 1)
    if observed < current:
        return min(target, current)
    return max(target, current + 1)


def _blend(previous: Optional[int], previous_samples: int, candidate: int) -> int:
    """按历史样本量加权融合：单次抖动不直接改写卡面"""
    if previous is None or previous_samples <= 0:
        return max(1, int(candidate))
    merged = (int(previous) * previous_samples + int(candidate)) / (previous_samples + 1)
    return max(1, int(round(merged)))


def _observed(value: Any) -> Optional[int]:
    try:
        return None if value is None else max(0, int(value))
    except (TypeError, ValueError):
        return None


def _current(primary: Any, fallback: Any) -> int:
    for candidate in (primary, fallback):
        try:
            if candidate is not None:
                return max(0, int(candidate))
        except (TypeError, ValueError):
            continue
    return 0


def _no_shrink(candidate: int, current: int) -> int:
    """R6 倒缩保护：候选轮次永不低于现行配额，杜绝反思卡把 24 轮砍到 16"""
    return max(1, int(candidate), int(current))


def _next_version(base_version: Optional[str], sample_size: int) -> str:
    """版本号随样本量单调递增（如 v1 -> v1.21），便于审计追踪"""
    base = str(base_version or "v1").split(_VERSION_SEPARATOR)[0] or "v1"
    return f"{base}{_VERSION_SEPARATOR}{sample_size}"


def mine_budget_card(
    trace: "BudgetUsageTrace",
    *,
    existing: Optional["BudgetCard"] = None,
    policy_version: Optional[str] = None,
) -> Optional[BudgetCardDraft]:
    """把一次验真任务的消耗快照折算为预算卡候选；无有效任务类型时返回 None"""
    task_type = normalize_task_type_key(getattr(trace, "task_type", "") or "")
    if not task_type:
        return None

    complexity = str(getattr(trace, "complexity", "") or "medium")
    previous_samples = int(getattr(existing, "sample_size", 0) or 0)
    sample_size = previous_samples + 1
    confidence = min(_CONFIDENCE_CAP, _CONFIDENCE_BASE + _CONFIDENCE_STEP * sample_size)

    current_rounds = _current(
        getattr(existing, "max_worker_rounds", None), getattr(trace, "max_worker_rounds", None)
    )
    rounds_observed = _observed(getattr(trace, "rounds_used", None))
    if rounds_observed is None:
        max_worker_rounds = max(1, current_rounds)
    else:
        rounds_buffer = max(1, int(math.ceil(rounds_observed * _ROUNDS_MARGIN_RATIO)))
        max_worker_rounds = _no_shrink(
            _blend(
                getattr(existing, "max_worker_rounds", None),
                previous_samples,
                _tighten(rounds_observed, current_rounds, rounds_buffer),
            ),
            current_rounds,
        )

    observed_relays = _observed(getattr(trace, "observed_max_step_relays", None))
    if not observed_relays:
        observed_relays = _observed(getattr(trace, "relays_used", 0)) or 0
    current_relays = _current(getattr(existing, "max_step_relays", None), getattr(trace, "max_step_relays", None))
    max_step_relays = _blend(
        getattr(existing, "max_step_relays", None),
        previous_samples,
        _tighten(observed_relays, current_relays, _RELAYS_BUFFER),
    )

    current_replans = _current(getattr(existing, "max_replans", None), getattr(trace, "max_replans", None))
    max_replans = _blend(
        getattr(existing, "max_replans", None),
        previous_samples,
        _tighten(_observed(getattr(trace, "replans_used", 0)) or 0, current_replans, _REPLANS_BUFFER),
    )

    current_concurrency = _current(
        getattr(existing, "max_concurrency", None), getattr(trace, "max_concurrency", None)
    )
    max_concurrency = _blend(
        getattr(existing, "max_concurrency", None),
        previous_samples,
        max(current_concurrency, _CONCURRENCY_FLOOR),
    )

    return BudgetCardDraft(
        artifact_id=budget_card_artifact_id(task_type, complexity),
        task_type=task_type,
        complexity=complexity,
        max_worker_rounds=max_worker_rounds,
        max_step_relays=max_step_relays,
        max_replans=max_replans,
        max_concurrency=max_concurrency,
        confidence=round(confidence, 2),
        sample_size=sample_size,
        policy_version=_next_version(policy_version or getattr(existing, "policy_version", None), sample_size),
    )


def render_budget_card(draft: BudgetCardDraft, *, session_id: str = "", source: str = "") -> str:
    """渲染候选卡 Markdown：front-matter 仅含结构化数值，正文只做人类可读说明"""
    lines = [
        "---",
        f"artifact_id: {draft.artifact_id}",
        f"task_type: {draft.task_type}",
        f"complexity: {draft.complexity}",
        f"max_worker_rounds: {draft.max_worker_rounds}",
        f"max_step_relays: {draft.max_step_relays}",
        f"max_replans: {draft.max_replans}",
        f"max_concurrency: {draft.max_concurrency}",
        f"confidence: {draft.confidence:.2f}",
        f"sample_size: {draft.sample_size}",
        f"policy_version: {draft.policy_version}",
        "---",
        "",
        f"# 预算卡候选 · {draft.task_type} · {draft.complexity}",
        "",
        "## 挖掘依据",
        "",
        f"- 累计样本量：{draft.sample_size}（达到门禁门槛后才会被上层采纳）",
        f"- 当前置信度：{draft.confidence:.2f}",
        f"- 数值来源：反思 agent 对验真任务消耗快照的确定性推导，非模型自由裁决",
        f"- 命中层级：{source or 'unknown'}",
        f"- 关联会话：{session_id or 'unknown'}",
        "",
        "## 治理约束",
        "",
        "- 本卡仅落 `debug` 候选区，`gold` / `release` 为强制只读，晋升需三阶段人工审核。",
        "- 数值口径与 `level_0` wiki 卡完全一致，通过门禁后即可被四级层级键解析直接采纳。",
        "",
    ]
    return "\n".join(lines)


__all__ = ["BudgetCardDraft", "mine_budget_card", "render_budget_card"]