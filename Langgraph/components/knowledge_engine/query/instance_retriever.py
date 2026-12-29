from __future__ import annotations

from typing import List, Optional

from knowledge_engine.frame_resolver.domain.models import InstanceRecord
from knowledge_engine.frame_resolver.domain.protocols import InstanceReader


class InstanceRetriever:
    """
    结构化历史实例与 Few-Shot 召回器（只读原子能力）：
    - 仅依赖 InstanceReader 只读协议
    - 专为场景代理与规划代理召回已消解代词的高密度事实记录
    """

    def __init__(self, instance_reader: InstanceReader) -> None:
        self._reader = instance_reader

    def retrieve_by_frame(
        self,
        frame_name: str,
        entity_filter: Optional[str] = None,
        limit: int = 5,
    ) -> List[InstanceRecord]:
        return self._reader.query_by_frame(
            frame_name=frame_name,
            entity_filter=entity_filter,
            limit=limit,
        )
