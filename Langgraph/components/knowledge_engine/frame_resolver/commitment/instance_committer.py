from __future__ import annotations

from knowledge_engine.frame_resolver.domain.models import (
    FrameObj,
    InstanceRecord,
    TaskSkeleton,
)
from knowledge_engine.frame_resolver.domain.protocols import (
    FrameUpdater,
    InstanceWriter,
    RoleExtractor,
)


class InstanceCommitter:
    """
    二阶段加载 (Hydration) 与原子提交 (Commit) 执行器：
    1. 拉取锁定帧的槽位定义，结合 prev_sentences 完成角色抽取与共指实体还原
    2. 若为既有帧命中：检查新词元挂载并异步累加 hit_count（驱动自动转正）
    3. 转化为不可变 InstanceRecord 并 Append-Only 落盘
    """

    def __init__(
        self,
        role_extractor: RoleExtractor,
        frame_updater: FrameUpdater,
        instance_writer: InstanceWriter,
    ) -> None:
        self._role_extractor = role_extractor
        self._frame_updater = frame_updater
        self._instance_writer = instance_writer

    async def execute(
        self,
        skeleton: TaskSkeleton,
        locked_frame: FrameObj,
        is_existing_frame_hit: bool,
    ) -> InstanceRecord:
        # 1. 二阶段角色槽位水合与共指还原
        extracted_roles = await self._role_extractor.extract_roles(
            skeleton=skeleton,
            locked_frame=locked_frame,
        )

        # 2. 既有帧命中时的词表热追加与活跃度续命
        if is_existing_frame_hit:
            if skeleton.candidate_lu not in locked_frame.lex_units:
                self._frame_updater.bind_lu_to_frame(
                    locked_frame.frame_name, skeleton.candidate_lu
                )
            self._frame_updater.enqueue_hit(locked_frame.frame_name)

        # 3. 原子提交落盘
        record = skeleton.to_instance_record(roles=extracted_roles)
        self._instance_writer.append(record)
        return record
