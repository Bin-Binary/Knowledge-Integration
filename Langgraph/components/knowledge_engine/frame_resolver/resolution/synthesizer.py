from __future__ import annotations

from typing import Optional

from knowledge_engine.frame_resolver.domain.models import (
    FrameObj,
    TaskBindStatus,
    TaskSkeleton,
)
from knowledge_engine.frame_resolver.domain.protocols import (
    FrameCreator,
    FrameProvider,
    FrameUpdater,
)


class FrameSynthesizer:
    """
    分支 C 原子能力：无候选帧覆盖时的冷启动概念归纳建帧与索引热更新器
    """

    def __init__(
        self,
        frame_provider: FrameProvider,
        frame_updater: FrameUpdater,
        frame_creator: FrameCreator,
    ) -> None:
        self._frame_provider = frame_provider
        self._frame_updater = frame_updater
        self._frame_creator = frame_creator

    async def execute(
        self,
        skeleton: TaskSkeleton,
    ) -> Optional[FrameObj]:
        existing_names = self._frame_provider.list_all_frame_names()

        new_frame = await self._frame_creator.create_cold_start_frame(
            skeleton=skeleton,
            existing_frame_names=existing_names,
        )

        if new_frame is None:
            skeleton.bind_status = TaskBindStatus.DROPPED
            return None

        if skeleton.candidate_lu not in new_frame.lex_units:
            new_frame.lex_units.append(skeleton.candidate_lu)

        self._frame_updater.save_new_frame(new_frame)
        skeleton.lock_frame(new_frame.frame_name)
        return new_frame
