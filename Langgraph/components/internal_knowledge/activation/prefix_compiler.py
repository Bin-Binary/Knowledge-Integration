# /components/internal_knowledge/activation/prefix_compiler.py
"""统一查询编排门面：装配 normalizer -> converger -> renderer，支持单次调用动态插件覆盖。"""
from __future__ import annotations

from typing import Any, Dict, Optional

from components.internal_knowledge.activation.models import ActivationResult
from components.internal_knowledge.activation.registry import (
    ActivationPluginRegistry,
    ActivationStage,
)
from components.internal_knowledge.config import (
    FrameKnowledgeConfig,
    load_frame_knowledge_config,
)


class PrefixCompiler:
    """静态认知前缀编译门面：三槽位插件按需注入并顺序编排"""

    def __init__(
        self,
        storage: Any,
        config: Optional[FrameKnowledgeConfig] = None,
        embedding_client: Optional[Any] = None,
        config_path: Optional[str] = None,
    ) -> None:
        self._storage = storage
        self._config = config or load_frame_knowledge_config(config_path)
        self._embedding_client = embedding_client
        ActivationPluginRegistry.discover()

    def _shared_deps(self) -> Dict[str, Any]:
        """三槽位共享依赖集合（按 __init__ 签名按需注入）"""
        return {
            "config": self._config,
            "storage": self._storage,
            "embedding_client": self._embedding_client,
        }

    def _resolve(self, stage: ActivationStage, name: Optional[str]) -> Any:
        """解析指定槽位算子实例"""
        return ActivationPluginRegistry.resolve(stage, active_name=name, shared_deps=self._shared_deps())

    def activate_prefix(
        self,
        query: str,
        max_hops: Optional[int] = None,
        include_draft: Optional[bool] = None,
        normalizer_name: Optional[str] = None,
        converger_name: Optional[str] = None,
        renderer_name: Optional[str] = None,
    ) -> ActivationResult:
        """编排三槽位：归一化 -> 收敛裁决 -> 前缀渲染（支持单次调用动态覆盖插件名）"""
        activation = self._config.activation
        normalizer = self._resolve(
            ActivationStage.NORMALIZE, normalizer_name or activation.active_normalizer
        )
        normalized = normalizer.normalize(query)
        converger = self._resolve(
            ActivationStage.CONVERGE, converger_name or activation.active_converger
        )
        draft = activation.include_draft if include_draft is None else include_draft
        entries = converger.converge(
            normalized,
            max_entry_frames=activation.max_entry_frames,
            include_draft=draft,
        )
        if not entries:
            return ActivationResult(is_activated=False)
        renderer = self._resolve(
            ActivationStage.RENDER, renderer_name or activation.active_renderer
        )
        hops = activation.max_hops if max_hops is None else max_hops
        diffused, source_ids, prefix = renderer.render(entries, max_hops=hops)
        return ActivationResult(
            is_activated=True,
            entry_frames=entries,
            diffused_frames=diffused,
            source_info_ids=source_ids,
            rendered_prefix=prefix,
        )