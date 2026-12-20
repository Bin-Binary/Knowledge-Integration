# app/llm_factory.py
import logging
import os
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from config import AgentSystemConfig, LLMProfileConfig
from infra.llm import HybridLangChainAdapter, ModelRecoveryRegistry, ResilientChatModel
from infra.observability.token_usage import TokenUsageRecorder

logger = logging.getLogger(__name__)

_PROXY_KEYS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "http_proxy",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
    "OPENAI_PROXY",
)


@contextmanager
def temporary_no_proxy(enabled: bool = True) -> Iterator[None]:
    """仅在客户端实例化期间临时屏蔽代理环境变量，退出立刻无损恢复"""
    if not enabled:
        yield
        return
    saved_env = {k: os.environ.pop(k) for k in _PROXY_KEYS if k in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved_env)


def build_raw_chat_model(sys_cfg: AgentSystemConfig, role: str) -> BaseChatModel:
    """构建底层原生 ChatOpenAI 实例"""
    profile: LLMProfileConfig = sys_cfg.get_llm_profile(role)

    with temporary_no_proxy(enabled=profile.bypass_proxy):
        sync_client = httpx.Client(
            trust_env=not profile.bypass_proxy,
            timeout=profile.timeout_seconds,
        )
        async_client = httpx.AsyncClient(
            trust_env=not profile.bypass_proxy,
            timeout=profile.timeout_seconds,
        )

    return ChatOpenAI(
        model=profile.model_name,
        temperature=profile.temperature,
        max_tokens=profile.max_tokens,
        timeout=profile.timeout_seconds,
        max_retries=profile.max_retries,
        api_key=profile.get_plain_api_key(),
        base_url=profile.base_url,
        http_client=sync_client,
        http_async_client=async_client,
        extra_body=profile.extra_body,
    )


def _get_or_fallback_chat_model(
    sys_cfg: AgentSystemConfig, role: str, fallback: BaseChatModel
) -> BaseChatModel:
    """按角色获取原生模型实例，未配置时平滑回退"""
    try:
        model = build_raw_chat_model(sys_cfg, role)
        logger.info(
            "[LLMFactory] Initialized raw chat model for role '%s' (model=%s)",
            role,
            sys_cfg.get_llm_profile(role).model_name,
        )
        return model
    except KeyError:
        logger.warning(
            "[LLMFactory] Profile for role '%s' not found in config; falling back to default model!",
            role,
        )
        return fallback


def build_adapter_pool(sys_cfg: AgentSystemConfig) -> Dict[str, HybridLangChainAdapter]:
    """
    构建全系统多角色高可用模型适配器池（单一事实来源）：
    - 所有容灾、网关 400 重发与 L1 格式自愈唯一下沉至 ResilientChatModel；
    - 普通业务组件（Intent / Planner / RAG）与 DeepAgent 主图及动态 Subagent 共享同一高可用底座。
    """
    intent_raw = build_raw_chat_model(sys_cfg, "intent")
    recovery_raw = _get_or_fallback_chat_model(sys_cfg, "recovery", intent_raw)
    knowledge_raw = _get_or_fallback_chat_model(sys_cfg, "knowledge", intent_raw)
    executor_raw = _get_or_fallback_chat_model(sys_cfg, "executor", intent_raw)
    planner_raw = _get_or_fallback_chat_model(sys_cfg, "planner", executor_raw)

    default_strategies = ModelRecoveryRegistry.build_pipeline()

    def _wrap_adapter(
        primary: BaseChatModel,
        backup: Optional[BaseChatModel],
    ) -> HybridLangChainAdapter:
        effective_backup = None if (backup is None or primary is backup) else backup
        resilient_model = ResilientChatModel(
            primary=primary,
            backup=effective_backup,
            recovery_strategies=default_strategies,
            usage_sink=TokenUsageRecorder.shared(),
        )
        return HybridLangChainAdapter(chat_model=resilient_model)

    return {
        "intent": _wrap_adapter(intent_raw, recovery_raw),
        "knowledge": _wrap_adapter(knowledge_raw, recovery_raw),
        "executor": _wrap_adapter(executor_raw, recovery_raw),
        "planner": _wrap_adapter(planner_raw, recovery_raw),
        # L2 恢复节点自身不再挂载备模切备，仅保留输入消毒与网关 400 原地重发
        "recovery": HybridLangChainAdapter(
            chat_model=ResilientChatModel(
                primary=recovery_raw,
                backup=None,
                recovery_strategies=ModelRecoveryRegistry.build_pipeline(
                    order=("transient_gateway_400_retry",)
                ),
                usage_sink=TokenUsageRecorder.shared(),
            )
        ),
    }
