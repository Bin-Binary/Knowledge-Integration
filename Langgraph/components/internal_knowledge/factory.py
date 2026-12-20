# /components/internal_knowledge/factory.py
"""默认构建工厂：系统配置覆写 + 知识引擎/运行时记忆的唯一装配入口（阈值零硬编码）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Union

from components.internal_knowledge.config import (
    FrameKnowledgeConfig,
    load_frame_knowledge_config,
    resolve_repo_relative_path,
)
from components.internal_knowledge.internal_knowledge_engine import InternalKnowledgeEngine
from components.internal_knowledge.memory.router import IsomorphicMemoryRouter, MemoryOpContext
from components.internal_knowledge.memory.session_pool import SessionVaultPool
from protocols.llm import StructuredLLMProtocol

DEFAULT_POOL_MAX_CACHED = 128
PathLike = Union[str, Path]


def build_knowledge_config(
    config_path: Optional[PathLike] = None,
    vault_root: Optional[PathLike] = None,
    quality_threshold: Optional[float] = None,
    max_concurrency: Optional[int] = None,
    organize_timeout_seconds: Optional[float] = None,
) -> FrameKnowledgeConfig:
    """以内聚 YAML 为基线叠加系统级覆写项：绝对路径统一解析到仓库根。"""
    base = load_frame_knowledge_config(config_path)
    storage = base.storage
    if vault_root:
        storage = storage.model_copy(
            update={"vault_root": str(resolve_repo_relative_path(vault_root))}
        )
    overrides = {
        "quality_threshold": quality_threshold,
        "max_concurrency": max_concurrency,
        "organize_timeout_seconds": organize_timeout_seconds,
    }
    overrides = {key: value for key, value in overrides.items() if value is not None}
    organization = base.organization.model_copy(update=overrides) if overrides else base.organization
    if storage is base.storage and organization is base.organization:
        return base
    return base.model_copy(update={"storage": storage, "organization": organization})


def create_default_knowledge_engine(
    llm_client: StructuredLLMProtocol,
    vault_root: Optional[PathLike] = None,
    workspace_root: Optional[PathLike] = None,
    quality_threshold: Optional[float] = None,
    max_concurrency: Optional[int] = None,
    organize_timeout_seconds: Optional[float] = None,
    config_path: Optional[PathLike] = None,
    embedding_client: Optional[Any] = None,
) -> InternalKnowledgeEngine:
    """构建全局知识引擎：路径/阈值全部经配置收口，调用方不得传魔法数。"""
    config = build_knowledge_config(
        config_path=config_path,
        vault_root=vault_root,
        quality_threshold=quality_threshold,
        max_concurrency=max_concurrency,
        organize_timeout_seconds=organize_timeout_seconds,
    )
    return InternalKnowledgeEngine(
        llm_client=llm_client,
        config=config,
        embedding_client=embedding_client,
        workspace_root=str(workspace_root) if workspace_root else None,
    )


def build_runtime_memory(
    knowledge_engine: Optional[InternalKnowledgeEngine],
    runtime_root: PathLike,
    max_cached: Optional[int] = None,
    index_cache_max: Optional[int] = None,
    user_store: Optional[Any] = None,
) -> IsomorphicMemoryRouter:
    """装配会话级瞬态记忆路由：物理隔离于全局 frame_vault，晋升统一走知识引擎。"""
    cap = max(int(max_cached or index_cache_max or DEFAULT_POOL_MAX_CACHED), 1)
    pool = SessionVaultPool(
        runtime_root=runtime_root, max_cached=cap, index_cache_max=index_cache_max
    )
    context = MemoryOpContext(
        pool=pool,
        global_storage=knowledge_engine.storage if knowledge_engine else None,
        global_engine=knowledge_engine,
        user_store=user_store,
    )
    return IsomorphicMemoryRouter(context)