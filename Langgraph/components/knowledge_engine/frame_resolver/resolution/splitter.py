from __future__ import annotations

from typing import List, Optional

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


class FrameSplitter:
    """
    分支 B 原子能力：候选框架核心结构冲突时的帧裂变与索引热更新器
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
        conflict_reason: str,
    ) -> Optional[FrameObj]:
        conflicted_objs: List[FrameObj] = [
            fobj
            for name in skeleton.candidate_frames
            if (fobj := self._frame_provider.get_frame(name)) is not None
        ]
        existing_names = self._frame_provider.list_all_frame_names()

        fission_frame = await self._frame_creator.create_fission_frame(
            skeleton=skeleton,
            conflicted_frames=conflicted_objs,
            conflict_reason=conflict_reason,
            existing_frame_names=existing_names,
        )

        if fission_frame is None:
            skeleton.bind_status = TaskBindStatus.DROPPED
            return None

        if skeleton.candidate_lu not in fission_frame.lex_units:
            fission_frame.lex_units.append(skeleton.candidate_lu)

        self._frame_updater.save_new_frame(fission_frame)
        skeleton.lock_frame(fission_frame.frame_name)
        return fission_frame
