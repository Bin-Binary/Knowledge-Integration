from __future__ import annotations

from typing import List, Optional

from knowledge_engine.frame_resolver.domain.models import (
    TaskBindStatus,
    TaskSkeleton,
    TextSpan,
)
from knowledge_engine.frame_resolver.domain.protocols import FrameProvider


class CandidateRouter:
    """
    路由与半实例化执行器（阶段 1 原子能力）：
    - 仅依赖 FrameProvider 只读协议，与上游 trigger_extractor 100% 互不感知
    - 负责查询内存 LU 倒排索引获取候选语义帧列表，并组装处于 Created 游离态的 TaskSkeleton
    """

    def __init__(self, frame_provider: FrameProvider) -> None:
        self._frame_provider = frame_provider

    async def execute(
        self,
        text_raw: str,
        candidate_lu: str,
        target_spans: List[TextSpan],
        prev_sentences: Optional[List[str]] = None,
    ) -> TaskSkeleton:
        candidate_frames = self._frame_provider.get_candidate_frames(candidate_lu)

        return TaskSkeleton(
            prev_sentences=list(prev_sentences) if prev_sentences else [],
            text_raw=text_raw,
            candidate_lu=candidate_lu,
            target_spans=target_spans,
            candidate_frames=candidate_frames,
            bind_status=TaskBindStatus.CREATED,
        )
