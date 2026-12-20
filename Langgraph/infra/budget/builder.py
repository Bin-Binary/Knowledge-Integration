# /infra/budget/builder.py
"""预算解析器本体与装配入口（D14 / D16）。

候选参数按 BudgetResolver 签名自适应裁剪；新增卡片来源只需在 infra/budget/sources/ 注册，
本文件与上层装配代码均无需改动。
"""
from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from infra.budget.card import promote_legacy_rounds
from infra.budget.keys import (
    ComplexityPolicyProtocol, TaskTypeCatalogProtocol, derive_coarse_task_type,
    derive_complexity, derive_task_type, effective_complexity, has_drift,
)
from infra.budget.resolution import (
    LEVEL_COARSE, LEVEL_FINE, LEVEL_POLICY, LEVEL_STATIC, PHASE_COARSE, PHASE_FINE,
    BudgetCardSource, BudgetCardSourceRegistry, BudgetKey, BudgetPayload, BudgetResolution,
)
from infra.param_binding import bind_kwargs

logger = logging.getLogger(__name__)

_LEGACY_ALIAS_KEYS: Tuple[str, ...] = ("max_rounds", "max_worker_rounds")


class BudgetResolver:
    """四级层级键解析器：level_0 细键卡 → level_1 粗键卡 → level_2 policy 种子 → level_3 静态表"""

    def __init__(
        self,
        *,
        catalog: TaskTypeCatalogProtocol,
        complexity_policy: ComplexityPolicyProtocol,
        defaults: BudgetPayload,
        static_rounds: Callable[[str], int],
        min_confidence: float = 0.7,
        min_sample_size: int = 20,
        allowed_keys: Optional[Sequence[str]] = None,
        sources: Sequence[BudgetCardSource] = (),
    ) -> None:
        if not defaults.allocations:
            raise ValueError("BudgetResolver 初始化失败：defaults 兜底资源袋不能为空")
        for key in ("max_step_relays", "max_replans", "max_concurrency"):
            if key not in defaults.allocations:
                raise ValueError(f"BudgetResolver 初始化失败：defaults 必须提供 '{key}'")
        self._catalog = catalog
        self._complexity_policy = complexity_policy
        self._defaults = defaults
        self._static_rounds = static_rounds
        self._min_confidence = min_confidence
        self._min_sample_size = min_sample_size
        self._allowed_keys = list(allowed_keys) if allowed_keys else None
        self._sources: List[BudgetCardSource] = sorted(list(sources), key=lambda source: source.level)

    def resolve_for_intent(self, intent: Any) -> BudgetResolution:
        """相位 1：plan 尚不存在，只能吃粗键；level_0 细键卡物理跳过"""
        key = BudgetKey(
            task_type=derive_coarse_task_type(intent, self._catalog),
            intent=derive_coarse_task_type(intent, self._catalog),
            complexity=effective_complexity(None, None),
        )
        return self._resolve(key, phase=PHASE_COARSE)

    def resolve_for_plan(self, *, intent: Any, plan: Any) -> BudgetResolution:
        """相位 2：细键（intent + worker_sig）+ 结构派生复杂度，供 dispatcher / worker 消费"""
        steps = list(getattr(plan, "steps", []) or [])
        declared = getattr(plan, "declared_complexity", None)
        derived = derive_complexity(steps, self._complexity_policy)
        if has_drift(declared, derived):
            logger.warning(
                "[BudgetKey] complexity drift：declared=%s derived=%s（生效值取高，drift 供反思 agent 重算）",
                declared,
                derived,
            )
        key = BudgetKey(
            task_type=derive_task_type(intent, steps, self._catalog),
            intent=derive_coarse_task_type(intent, self._catalog),
            complexity=effective_complexity(declared, derived),
        )
        return self._resolve(key, phase=PHASE_FINE, declared=declared, derived=derived)

    def _resolve(
        self,
        key: BudgetKey,
        *,
        phase: str,
        declared: Optional[str] = None,
        derived: Optional[str] = None,
    ) -> BudgetResolution:
        payload = self._defaults
        source = f"level_{LEVEL_STATIC}"
        card_id: Optional[str] = None
        policy_version: Optional[str] = None
        static = int(self._static_rounds(key.complexity))

        for item in self._sources:
            if phase == PHASE_COARSE and item.level == LEVEL_FINE:
                continue
            lookup_key = replace(key, task_type=key.intent) if item.level == LEVEL_COARSE else key
            card = item.lookup(lookup_key)
            if card is None:
                continue
            if item.requires_gate and (
                card.confidence < self._min_confidence or card.sample_size < self._min_sample_size
            ):
                logger.debug(
                    "[BudgetResolve] level_%d 卡 '%s' 未过门禁，继续回退 (confidence=%.2f, sample=%d)",
                    item.level, card.card_id, card.confidence, card.sample_size,
                )
                continue
            payload = payload.merged(card, self._allowed_keys)
            source = f"level_{item.level}"
            card_id = card.card_id
            policy_version = card.policy_version
            break

        allocations = dict(payload.allocations)
        allocations.setdefault("max_worker_rounds", static)
        allocations["max_concurrency"] = max(1, int(allocations.get("max_concurrency", 1)))
        resolution = BudgetResolution(
            allocations,
            source=source,
            task_type=key.task_type,
            intent=key.intent,
            effective_complexity=key.complexity,
            card_id=card_id,
            policy_version=policy_version,
            declared_complexity=declared,
            derived_complexity=derived,
            static_rounds=static,
            allowed_keys=self._allowed_keys,
        )
        self._warn_policy_drift(key, resolution)
        logger.info(
            "[BudgetResolve] task_type=%s complexity=%s source=%s card=%s policy_version=%s allocations=%s",
            key.task_type, key.complexity, resolution.source, resolution.card_id,
            resolution.policy_version, resolution.allocations,
        )
        return resolution

    def _warn_policy_drift(self, key: BudgetKey, resolution: BudgetResolution) -> None:
        """RAG 卡与 policy 种子冲突时以卡为准，同时记 drift 供反思 agent 重算"""
        if resolution.source not in (f"level_{LEVEL_FINE}", f"level_{LEVEL_COARSE}"):
            return
        for item in self._sources:
            if item.level != LEVEL_POLICY:
                continue
            card = item.lookup(key)
            if card is None:
                return
            card_view = promote_legacy_rounds(dict(card.allocations))
            conflicts = [
                field
                for field, value in card_view.items()
                if value is not None and resolution.allocations.get(field) != value
            ]
            if conflicts:
                logger.warning(
                    "[BudgetResolve] 卡片与 policy 种子冲突，以卡片为准并记 drift：fields=%s card=%s",
                    conflicts, card.card_id,
                )
            return


def _resolve_path(config: Any, resolver_name: str, attr_name: str) -> Optional[str]:
    resolver = getattr(config, resolver_name, None)
    if callable(resolver):
        return str(resolver())
    value = getattr(config, attr_name, None)
    return str(value) if value else None


def build_budget_resolver(
    config: Any,
    *,
    catalog: TaskTypeCatalogProtocol,
    complexity_policy: ComplexityPolicyProtocol,
    sources: Optional[Sequence[BudgetCardSource]] = None,
    vault_root: Optional[str] = None,
) -> BudgetResolver:
    """按执行预算配置构造四级键解析器（sources 为空时自动从注册中心自发现）"""
    default_allocations: Dict[str, Any] = dict(config.default_allocations())
    allowed_keys = sorted({*default_allocations, *_LEGACY_ALIAS_KEYS})
    source_params = {
        "config": config,
        "catalog": catalog,
        "policy_path": _resolve_path(config, "resolved_policy_path", "policy_path"),
        "vault_root": vault_root,
        "allowed_keys": allowed_keys,
    }
    candidates = {
        "catalog": catalog,
        "complexity_policy": complexity_policy,
        "defaults": BudgetPayload(default_allocations),
        "static_rounds": config.rounds_for,
        "min_confidence": config.policy_gate.min_confidence,
        "min_sample_size": config.policy_gate.min_sample_size,
        "allowed_keys": allowed_keys,
        "sources": list(sources)
        if sources is not None
        else BudgetCardSourceRegistry.build_all(**source_params),
    }
    return BudgetResolver(**bind_kwargs(BudgetResolver, candidates))


__all__ = ["BudgetResolver", "build_budget_resolver"]