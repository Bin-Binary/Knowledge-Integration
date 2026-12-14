# /infra/budget/builder.py
"""预算解析器装配入口（D14 / D16）。

候选参数按 BudgetResolver 签名自适应裁剪；新增卡片来源只需在 infra/budget/sources/ 注册，
本文件与上层装配代码均无需改动。
"""
from __future__ import annotations

from typing import Any, Optional, Sequence

from infra.budget.keys import ComplexityPolicyProtocol, TaskTypeCatalogProtocol
from infra.budget.resolution import (
    BudgetCardSource,
    BudgetCardSourceRegistry,
    BudgetPayload,
    BudgetResolver,
)
from infra.param_binding import bind_kwargs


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
    source_params = {
        "config": config,
        "catalog": catalog,
        "policy_path": _resolve_path(config, "resolved_policy_path", "policy_path"),
        "vault_root": vault_root,
    }
    candidates = {
        "catalog": catalog,
        "complexity_policy": complexity_policy,
        "defaults": BudgetPayload(
            max_step_relays=config.defaults.max_step_relays,
            max_replans=config.defaults.max_replans,
            max_concurrency=config.defaults.max_concurrency,
        ),
        "static_rounds": config.rounds_for,
        "min_confidence": config.policy_gate.min_confidence,
        "min_sample_size": config.policy_gate.min_sample_size,
        "sources": list(sources)
        if sources is not None
        else BudgetCardSourceRegistry.build_all(**source_params),
    }
    return BudgetResolver(**bind_kwargs(BudgetResolver, candidates))


__all__ = ["build_budget_resolver"]