# app/assembly/stages/01_core_infra.py
from __future__ import annotations

from app.assembly.registry import AssemblyContext, ContainerAssemblyRegistry
from app.llm_factory import build_adapter_pool
from app.resilience_pipeline import ACTIVE_EXCEPTION_SPECS, RECOVERY_PIPELINE_ORDER
from components.intent import HybridIntentRecognizer
from components.recovery.composite_recovery import CompositeRecoveryManager
from components.recovery.registry import RecoveryPluginRegistry
from components.routing import CatalogRouter
from infra.registry_exception_mapper import RegistryExceptionMapper
from schemas import RouteCatalog

def _route_catalog(ctx: AssemblyContext) -> RouteCatalog:
    """路由阈值单一来源：以 execution_budget 兜底默认值覆盖业务目录同名字段"""
    return ctx.biz_cfg.route_catalog.model_copy(
        update={"min_confidence_threshold": ctx.sys_cfg.execution_budget.defaults.router_min_confidence_threshold}
    )


@ContainerAssemblyRegistry.register_stage("core_infra", priority=10)
def assemble_core_infra(ctx: AssemblyContext) -> None:
    adapters = build_adapter_pool(ctx.sys_cfg)
    exc_cfg = ctx.sys_cfg.exception_handling

    exception_mapper = RegistryExceptionMapper(
        default_category=exc_cfg.default_category,
        max_error_length=exc_cfg.max_error_length,
        enable_sanitization=exc_cfg.enable_sanitization,
    ).register_specs(ACTIVE_EXCEPTION_SPECS)

    handlers = RecoveryPluginRegistry.build_handlers(
        enabled_names=RECOVERY_PIPELINE_ORDER,
        shared_deps={
            "structured_llm": adapters["recovery"],
            "fallback_intent": exc_cfg.fallback_intent,
        },
    )
    recovery_manager = CompositeRecoveryManager(
        handlers=handlers,
        default_fallback_message=exc_cfg.default_fallback_message,
    )

    ctx.services.update(
        {
            "adapters": adapters,
            "exception_mapper": exception_mapper,
            "recovery_manager": recovery_manager,
            "intent_recognizer": HybridIntentRecognizer(
                catalog=ctx.biz_cfg.intent_catalog,
                llm_client=adapters["intent"],
                context_window_turns=ctx.sys_cfg.intent_recognition.context_window_turns,
                min_confidence=ctx.sys_cfg.intent_recognition.confidence_threshold,
            ),
            "router": CatalogRouter(catalog=_route_catalog(ctx)),
        }
    )
