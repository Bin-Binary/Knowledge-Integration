from __future__ import annotations

from typing import List, Optional, Tuple

from knowledge_engine.frame_resolver.domain.models import (
    FrameObj,
    TaskSkeleton,
)
from knowledge_engine.frame_resolver.domain.protocols import (
    FrameMatchJudge,
    FrameProvider,
    MatchDecisionType,
    MatchJudgeResult,
)


class FrameDisambiguator:
    """
    语义消歧与结构冲突检测器：
    当候选框架非空时，判定命中现有帧（MATCHED）或触发框架裂变（FISSION_REQUIRED）
    """

    def __init__(
        self,
        frame_provider: FrameProvider,
        match_judge: FrameMatchJudge,
    ) -> None:
        self._frame_provider = frame_provider
        self._match_judge = match_judge

    async def execute(
        self,
        skeleton: TaskSkeleton,
    ) -> Tuple[MatchJudgeResult, Optional[FrameObj]]:
        candidate_objs: List[FrameObj] = [
            fobj
            for name in skeleton.candidate_frames
            if (fobj := self._frame_provider.get_frame(name)) is not None
        ]

        result = await self._match_judge.judge_match(
            skeleton=skeleton,
            candidate_frames=candidate_objs,
        )

        if result.decision == MatchDecisionType.MATCHED:
            if not result.matched_frame_name:
                raise ValueError(
                    f"[FrameDisambiguator] Matched decision missing frame name for task '{skeleton.task_id}'."
                )
            locked_frame = self._frame_provider.get_frame(result.matched_frame_name)
            if locked_frame is None:
                raise KeyError(
                    f"[FrameDisambiguator] Matched frame '{result.matched_frame_name}' not found in provider."
                )
            skeleton.lock_frame(locked_frame.frame_name)
            return result, locked_frame

        # FISSION_REQUIRED：保持骨架处于未锁定游离态，将冲突原因交还上层路由至 FrameSplitter
        return result, None
