# /infra/budget/keys.py
"""预算层级键派生（D12 / D13）：纯函数，零 IO、零全局可变状态。

- task_type 只从封闭信号（intent + plan 结构）派生，不由 LLM 自由输出；
- complexity 以计划结构为权威证据，LLM 声明值仅作提示，取二者较大者（永不欠预算）。
"""
from __future__ import annotations

import re
from typing import Any, Optional, Protocol, Sequence, runtime_checkable

COMPLEXITY_ORDER: tuple[str, ...] = ("low", "medium", "high")
WRITE_WORKER_ID = "workspace_builder"

_NORMALIZE_PATTERN = re.compile(r"[\s\-]+")
_SIGNATURE_SEPARATOR = "/"


@runtime_checkable
class TaskTypeCatalogProtocol(Protocol):
    """任务类型白名单最小契约（配置模型与测试替身均满足）"""

    unknown_key: str

    def is_registered(self, task_type: str) -> bool: ...

    def refine_by_worker_sig(self, task_type: str) -> bool: ...


@runtime_checkable
class ComplexityPolicyProtocol(Protocol):
    """复杂度策略最小契约：三个档位维度 + 落盘加分 + 阈值"""

    step_count: Any
    dependency_depth: Any
    worker_count: Any
    write_step: Any
    level_thresholds: Any


def normalize_task_type(raw: Any) -> str:
    """intent 归一化：小写 + 连字符/空白统一为下划线，杜绝 log-analysis / log_analysis 键漂移"""
    text = str(raw or "").strip().lower()
    return _NORMALIZE_PATTERN.sub("_", text).strip("_")


def normalize_task_type_key(raw: Any) -> str:
    """细键归一化：只规约 intent 段，执行器签名段原样保留（避免 `|` 被改写造成键漂移）"""
    text = str(raw or "").strip()
    if not text:
        return ""
    intent, _, signature = text.partition(_SIGNATURE_SEPARATOR)
    normalized = normalize_task_type(intent)
    tail = signature.strip()
    return f"{normalized}{_SIGNATURE_SEPARATOR}{tail}" if tail else normalized


def worker_signature(steps: Sequence[Any]) -> str:
    """低基数执行器签名：写/只读 + 数量档位，避免 sorted(set(assigned_node)) 让桶数膨胀"""
    assigned = {str(getattr(step, "assigned_node", "") or "") for step in steps} - {""}
    mode = "write" if WRITE_WORKER_ID in assigned else "readonly"
    count = len(assigned)
    tier = "1" if count <= 1 else ("2-3" if count <= 3 else "4+")
    return f"{mode}|{tier}"


def derive_coarse_task_type(intent: Any, catalog: TaskTypeCatalogProtocol) -> str:
    """相位 1 粗键：plan 尚不存在，只吃裸 intent；未注册值归 __unknown__"""
    normalized = normalize_task_type(intent)
    return normalized if catalog.is_registered(normalized) else catalog.unknown_key


def derive_task_type(intent: Any, steps: Sequence[Any], catalog: TaskTypeCatalogProtocol) -> str:
    """相位 2 细键：先查白名单，再按 refine_by_worker_sig 决定是否追加执行器签名"""
    normalized = normalize_task_type(intent)
    if not catalog.is_registered(normalized):
        return catalog.unknown_key
    if not catalog.refine_by_worker_sig(normalized):
        return normalized
    return f"{normalized}/{worker_signature(steps)}"


def dependency_depth(steps: Sequence[Any]) -> int:
    """DAG 最长依赖链长度（环安全：回访直接按 1 计，不递归爆栈）"""
    nodes = {getattr(step, "step_id", index): step for index, step in enumerate(steps)}
    memo: dict[Any, int] = {}

    def _depth(step_id: Any, visiting: set) -> int:
        if step_id in memo:
            return memo[step_id]
        if step_id in visiting:
            return 1
        visiting.add(step_id)
        deps = [dep for dep in (getattr(nodes[step_id], "depends_on", []) or []) if dep in nodes]
        value = 1 if not deps else 1 + max(_depth(dep, visiting) for dep in deps)
        visiting.discard(step_id)
        memo[step_id] = value
        return value

    return max((_depth(step_id, set()) for step_id in nodes), default=0)


def derive_complexity(steps: Sequence[Any], policy: ComplexityPolicyProtocol) -> str:
    """四维打分：步数 + 依赖深度 + 落盘步骤 + 执行器种类，按阈值落档"""
    assigned = {str(getattr(step, "assigned_node", "") or "") for step in steps} - {""}
    score = (
        policy.step_count.score_for(len(steps))
        + policy.dependency_depth.score_for(dependency_depth(steps))
        + (policy.write_step.score if WRITE_WORKER_ID in assigned else 0)
        + policy.worker_count.score_for(len(assigned))
    )
    if score >= policy.level_thresholds.high:
        return "high"
    if score >= policy.level_thresholds.medium:
        return "medium"
    return "low"


def complexity_rank(level: Optional[str]) -> int:
    """复杂度排序秩；未知值返回 -1，便于被 max() 忽略"""
    try:
        return COMPLEXITY_ORDER.index(str(level))
    except ValueError:
        return -1


def effective_complexity(declared: Optional[str], derived: Optional[str]) -> str:
    """生效复杂度 = max(declared, derived)：任一方说高就用高，永不欠预算"""
    candidates = [level for level in (declared, derived) if complexity_rank(level) >= 0]
    if not candidates:
        return "medium"
    return max(candidates, key=complexity_rank)


def has_drift(declared: Optional[str], derived: Optional[str]) -> bool:
    """LLM 声明值与结构派生值不一致时返回 True（drift 是反思 agent 的优质特征）"""
    return (
        complexity_rank(declared) >= 0
        and complexity_rank(derived) >= 0
        and str(declared) != str(derived)
    )


_CARD_ID_TRANSLATION = str.maketrans({"/": "_", "\\": "_", "|": "-", ":": "_", "*": "_", "?": "_", '"': "_", "<": "_", ">": "_", " ": "_"})


def _safe_segment(value: Any) -> str:
    """把键片段规约为路径安全片段（写入方与解析方共用，杜绝文件名非法字符）"""
    return str(value).strip().translate(_CARD_ID_TRANSLATION).strip("_") or "unknown"


def budget_card_artifact_id(task_type: str, complexity: str) -> str:
    """预算卡确定性 artifact_id：`budget_policy__<task_type>__<complexity>`"""
    return f"budget_policy__{_safe_segment(task_type)}__{_safe_segment(complexity)}"


__all__ = [    "COMPLEXITY_ORDER",
    "WRITE_WORKER_ID",
    "ComplexityPolicyProtocol",
    "TaskTypeCatalogProtocol",
    "budget_card_artifact_id",
    "complexity_rank",    "dependency_depth",
    "derive_coarse_task_type",
    "derive_complexity",
    "derive_task_type",
    "effective_complexity",
    "has_drift",
    "normalize_task_type",
    "normalize_task_type_key",
    "worker_signature",
]